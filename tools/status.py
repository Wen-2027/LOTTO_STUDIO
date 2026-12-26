"""The live part of CHECKPOINT.md, made from what GitHub holds (D-083).

  status.py           rewrite the leases, the open pull requests and the counts
  status.py --push    the same, then send CHECKPOINT.md alone to next: a status change
                      waits for no pull request; any other changed file refuses it
  status.py --risk    how much audit the changes since origin/next need
  status.py --merge N put pull request N into next, if it is MERGE_READY

Sources: CLAIM and RELEASE comments, lock branches, open pull requests, their checks and
the auditor's comments. Only the owner's account counts (the repository is public). All
roles share it, so who wrote a verdict is a record here, not a proof. Needs git and gh.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import check_repo

ROOT = Path(__file__).resolve().parent.parent
NAME = "CHECKPOINT.md"
START, END = "<!-- 以下由 tools/status.py 產生，不手改 -->", "<!-- 產生結束 -->"
LOW, GENERAL, CORE = "低風險", "一般", "核心"
# What no rule names is core. Order: the first match decides.
RISKS: tuple[tuple[str, str], ...] = (
    (r"README\.md|BLUEPRINT\.md", LOW),
    (r"src/lotto_studio/ui/(remote\.\w+|local_data\.py)", CORE),  # credentials, private data
    (r"src/lotto_studio/ui/.*|tests/.*|ARCHITECTURE\.md|UI_UX\.md|AGENTS\.md", GENERAL),
)
AUDITOR = re.compile(r"\[L-A07\]")
VERDICT = re.compile(r"\*\*(PASS|FAIL|BLOCKED|NOT VERIFIED)")
SHA = re.compile(r"(?<![0-9a-f])[0-9a-f]{7,40}(?![0-9a-f])")
FULL, WAITED = 3, timedelta(minutes=60)  # then a second auditor is called


def risk(paths: Iterable[str]) -> str:
    """The highest level of any path; nothing changed counts as core, too."""
    levels = [next((level for rule, level in RISKS if re.fullmatch(rule, path)), CORE)
              for path in paths]
    return max(levels, key=(LOW, GENERAL, CORE).index, default=CORE)


def verdicts(comments: Sequence[dict[str, Any]], head: str) -> tuple[str, int]:
    """(the auditor's last word on exactly this head, how often a head was sent back)."""
    word, back = "", 0
    for comment in sorted(comments, key=lambda c: (c["created_at"], c["id"])):
        line = comment["body"].strip().split("\n")[0]
        found = VERDICT.search(line)
        if (comment["author_association"] != "OWNER" or not AUDITOR.match(line) or not found):
            continue
        back += found[1] != "PASS"
        if any(head.startswith(sha) for sha in SHA.findall(line)):
            word = found[1]
    return word, back


def state(level: str, checks: Sequence[str | None], word: str) -> str:
    """`checks`: the conclusions of repo-gate on the head; None while it runs."""
    if word not in ("", "PASS") or any(c not in (None, "success") for c in checks):
        return "REWORK"
    done = bool(checks) and all(c == "success" for c in checks)
    return "MERGE_READY" if done and (word == "PASS" or level == LOW) else "REVIEW"


def table(leases: Sequence[Sequence[str]], pulls: Sequence[Sequence[str]]) -> str:
    def rows(head: str, lines: Sequence[Sequence[str]]) -> list[str]:
        return [head, "|" + "---|" * (head.count("|") - 1),
                *(f"| {' | '.join(cell.replace('|', '／') for cell in line)} |" for line in lines)]
    return "\n".join([START, *rows("| ID | 代次 | 租約到期（UTC） | 施工者 |", leases), "",
                      *rows("| 待審與待整合 | 任務 | 稽核分級 | 狀態 | 送審（UTC） | 退修 |", pulls), END])


def replaced(text: str, block: str) -> str:
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        raise ValueError(f"{NAME}: the generated part is not marked exactly once")
    return text[:text.index(START)] + block + text[text.index(END) + len(END):]


def run(*command: str, env: dict[str, str] | None = None) -> str:
    return subprocess.run(command, cwd=ROOT, check=True, stdout=subprocess.PIPE, timeout=120,
                          encoding="utf-8", env=env).stdout.strip()


def pages(path: str, most: int = 10) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for page in range(1, most + 1):
        part = json.loads(run("gh", "api", f"{path}{'&' if '?' in path else '?'}"
                                           f"per_page=100&page={page}"))
        found += part
        if len(part) < 100:
            break
    return found


def repository() -> str:
    url = run("git", "remote", "get-url", "origin")
    return "repos/" + re.search(r"[/:]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)[1]


def leases(repo: str, now: datetime) -> list[list[str]]:
    comments = pages(f"{repo}/issues/comments?sort=created&direction=desc", 3)
    locks = {line.split("refs/heads/")[-1] for line in run(
        "git", "ls-remote", "origin", "refs/heads/claude/lock-*").splitlines()}
    claims = (check_repo.LEASE_CLAIM.match(c["body"].strip()) for c in comments)
    rows = []
    for task in sorted({claim[1] for claim in claims if claim}):
        problem, line = check_repo.lease_problem(task, comments, locks, now)
        if not problem:
            claim = check_repo.LEASE_CLAIM.match(line)
            worker = line[line.index("[CLAIM]") + 7:line.index(task, line.index("[CLAIM]"))]
            rows.append([task, f"g{claim[2]}", check_repo.LEASE_UNTIL.search(line)[1],
                         worker.strip() or "未載明"])
    return rows


def pull_row(repo: str, pull: dict[str, Any]) -> list[str]:
    number, head = pull["number"], pull["head"]["sha"]
    files = pages(f"{repo}/pulls/{number}/files")
    level = risk(p for f in files for p in (f["filename"], f.get("previous_filename")) if p)
    word, back = verdicts(pages(f"{repo}/issues/{number}/comments"), head)
    runs = json.loads(run("gh", "api", f"{repo}/commits/{head}/check-runs?per_page=100"))
    checks = [c["conclusion"] for c in runs["check_runs"] if c["name"] == "repo-gate"]
    commit = json.loads(run("gh", "api", f"{repo}/git/commits/{head}"))["committer"]["date"]
    tasks = "、".join(dict.fromkeys(check_repo.TASK.findall(pull["title"]))) or "—"
    return [f"PR {number}", tasks, level, state(level, checks, word),
            max(pull["created_at"], commit), str(back)]


def pulls(repo: str) -> list[list[str]]:
    """Not listed: drafts, other bases and pull requests from other repositories."""
    return [pull_row(repo, pull) for pull in pages(f"{repo}/pulls?state=open&base=next")
            if not pull["draft"] and (pull["head"]["repo"] or {}).get("id")
            == pull["base"]["repo"]["id"]]


def second_auditor(rows: Sequence[Sequence[str]], now: datetime) -> str:
    waiting = [datetime.strptime(row[4], "%Y-%m-%dT%H:%M:%SZ") for row in rows
               if row[3] == "REVIEW"]
    if len(waiting) >= FULL or any(now - since > WAITED for since in waiting):
        return "待審過多或過久：加派第二稽核者。"
    return ""


def rewrite(repo: str) -> None:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    rows, path = pulls(repo), ROOT / NAME
    text = path.read_text(encoding="utf-8")
    path.write_text(replaced(text, table(leases(repo, now), rows)), encoding="utf-8")
    check_repo.write_stats(path)
    print(second_auditor(rows, now) or "待審未達加派條件。")


def tree_with(base: str, blob: str) -> str:
    """The tree of `base` with this CHECKPOINT.md; the working copy is not touched."""
    with tempfile.TemporaryDirectory() as folder:
        env = os.environ | {"GIT_INDEX_FILE": str(Path(folder) / "index")}
        run("git", "read-tree", base, env=env)
        run("git", "update-index", "--cacheinfo", f"100644,{blob},{NAME}", env=env)
        return run("git", "write-tree", env=env)


def send(tree: str, parent: str, message: str) -> str:
    commit = run("git", "commit-tree", tree, "-p", parent, "-m", message)
    run("git", "push", "-q", "origin", f"{commit}:refs/heads/next")  # never forced
    run("git", "fetch", "-q", "origin", "next")
    return commit


def trailers(commit: str) -> str:
    lines = run("git", "log", "-1", "--format=%B", commit).splitlines()
    return "\n".join(line for line in lines if line.startswith("Co-Authored-By:"))


def push() -> int:
    run("git", "fetch", "-q", "origin", "next")
    changed = run("git", "diff", "--name-only", "origin/next").splitlines()
    changed += run("git", "ls-files", "--others", "--exclude-standard").splitlines()
    if changed != [NAME]:
        print(f"not sent: {'nothing changed' if not changed else '、'.join(changed)}")
        return 0 if not changed else 1
    if subprocess.run([sys.executable, "tools/check_repo.py"], cwd=ROOT, timeout=120).returncode:
        return 1
    tree = tree_with("origin/next", run("git", "hash-object", "-w", NAME))
    commit = send(tree, run("git", "rev-parse", "origin/next"),
                  "狀態同步（tools/status.py，只改 CHECKPOINT）\n\n" + trailers("origin/next"))
    print(f"next={commit}")
    return 0


def merge(repo: str, number: str) -> int:
    pull = json.loads(run("gh", "api", f"{repo}/pulls/{int(number)}"))
    row, head = pull_row(repo, pull), pull["head"]["sha"]
    if pull["state"] != "open" or pull["base"]["ref"] != "next" or row[3] != "MERGE_READY":
        print(f"not merged: {pull['state']}, {pull['base']['ref']}, {row[3]}")
        return 1
    run("git", "fetch", "-q", "origin", "next", head)
    base = run("git", "merge-base", "origin/next", head)
    since = run("git", "diff", "--name-only", base, "origin/next").splitlines()
    ours = run("git", "diff", "--name-only", base, head).splitlines()
    if set(since) - {NAME} or (since and NAME in ours):  # status alone may have moved on
        print(f"not merged: next changed since: {'、'.join(since)}")
        return 1
    tree = tree_with(head, run("git", "rev-parse", f"origin/next:{NAME}")) if since else (
        run("git", "rev-parse", f"{head}^{{tree}}"))
    why = "L-A07 PASS" if row[2] != LOW else f"{LOW}：CI 通過，事後抽查"
    commit = send(tree, run("git", "rev-parse", "origin/next"),
                  f"{pull['title']} (#{number})\n\nAudited head: {head} ({why})\n\n{trailers(head)}")
    note = (f"已以 squash 併入 `next`（{commit}）；{row[2]}，{why}。\n\n---\n"
            "_Generated by [Claude Code](https://claude.ai/code)_\n")
    run("gh", "api", f"{repo}/issues/{number}/comments", "-f", f"body={note}")
    run("gh", "api", "-X", "PATCH", f"{repo}/pulls/{number}", "-f", "state=closed")
    print(f"next={commit}")
    return 0


def main(arguments: Sequence[str]) -> int:
    if arguments and arguments[0] == "--risk":
        run("git", "fetch", "-q", "origin", "next")
        print(risk(run("git", "diff", "--name-only", "--no-renames",
                       "origin/next...HEAD").splitlines()))
        return 0
    if len(arguments) == 2 and arguments[0] == "--merge":
        return merge(repository(), arguments[1])
    if list(arguments) not in ([], ["--push"]):
        print(__doc__)
        return 2
    rewrite(repository())
    return push() if arguments else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

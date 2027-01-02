"""The live part of CHECKPOINT.md, made from what GitHub holds (D-083).

  status.py           rewrite the leases, the open pull requests, task states and counts
  status.py --push    the same, then send CHECKPOINT.md alone to next. HEAD must be the
                      newest next, and only status may differ: the generated part, the
                      date, a task's state, its 原因 and 下一步. The rest needs an audit
  status.py --risk    how much audit the changes since origin/next need
  status.py --merge N put pull request N into next, if it is MERGE_READY
  status.py --claim T-NN L-AXX NOTE
                      take a lease: the task's row on next first, then lock, CLAIM
                      and a read-back of the comment by its id
  status.py --submit T-NN N
                      from the work's own checkout: give the lease back as handed in with
                      pull request N, only if all is committed, pushed and shown there
  status.py --rulings every page of Issue #1; the chief's comments not yet answered by id
                      (every run prints it first. --merge does nothing when the issue
                      could not be read in full or an unanswered ruling says to hold;
                      status syncing is never held by it)

Sources: CLAIM and RELEASE comments, lock branches, open pull requests, their checks, the
auditor's comments and the subjects of the commits in next. Only the owner's account counts
(the repository is public). Needs git and gh.

The state cell of an open task follows that evidence: a live lease is LEASED, an open pull
request that builds the task is REVIEW or REWORK. The generated part records what a person
had written there and puts it back when the evidence is gone; WAIT and BLOCKED are never
touched. A READY task that a commit in next already names is listed and not counted as
claimable; a title can name a task whose work is only partly in.

A title says what it builds in two places only: a list before a colon (「T-31 P0：」) or after
「整合併入」 at its start, and whole items of the parentheses that end it (「（T-105，只評估不啟用）」).
A number anywhere else is a mention; the branch then says the task, unless the title adds a range.
An open pull request whose title mentions a task that is not counted gets a printed hint (T-131);
the way to write a title is in GOVERNANCE section 3.

A release into main carries its head and that head's CI result in its body (GOVERNANCE,
G-REL): the line is made here from what GitHub holds and printed while the body lacks it;
until then the pull request is not shown as MERGE_READY. The rest of the release list is
written by hand, but each of its items must be there with a result (list_gap). Both checks
read only what the page shows as text (visible).

Verdicts: a PASS counts only from the owner's account, posted through the Claude app, with
"head <SHA>" on its first line. THIS DOES NOT TELL THE AUDITOR FROM THE BUILDER: every
session posts under the same account and app, and GitHub records nothing else that differs.
Who wrote a verdict is a record here, not a proof of independence.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Collection, Iterable, Mapping, Sequence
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
    (r"src/lotto_studio/ui/(charts|health_view|messages|texts|widgets)"
     r"\.py", GENERAL),  # display only; the other pages check, compute or hold data
    (r"tests/.*|ARCHITECTURE\.md|UI_UX\.md|AGENTS\.md", GENERAL),
)
AUDITOR = re.compile(r"\[L-A07\]")
AUDIT_APP = "claude"                      # performed_via_github_app of an audit comment
CHIEF = re.compile(r"\A\s*[\[【]L-A00")      # the project chief's ruling
ANSWER = re.compile(r"\A\s*\[L-A04\]\[ACK")  # our acknowledgement; it names comment ids
# a ruling that stops merging: 停併, or a "do not / not yet" word shortly before 併 or 整合
HOLD = re.compile(r"停併|(暫停|停止|暫緩|不得|不可|不要|勿|先不|先別)[^。；\n]{0,6}(併|整合)")
ANSWERED_BEFORE = 8109947286              # older rulings are recorded in DECISION_LOG
VERDICT = re.compile(r"\*\*(PASS|FAIL|BLOCKED|NOT VERIFIED)")
SHA = re.compile(r"(?<![0-9a-f])[0-9a-f]{7,40}(?![0-9a-f])")
NAMED_HEAD = re.compile(r"(?<![A-Za-z])head[\s:：=＝]*`?([0-9a-f]{7,40})(?![0-9a-f])")
RANGE = re.compile(r"T-\d{2,}\s*[～~–-]\s*T-\d{2,}")  # tasks being added, not worked on
LIST = r"T-\d{2,}(?:\s*[、／/]\s*T-\d{2,})*"  # where a title builds tasks: see above
LEADING = re.compile(rf"整合併入 ({LIST})|({LIST})(?: [^\s：:，,、]{{1,6}})?\s*[：:]")
CLOSING = re.compile(r"[（(]([^（）()]*)[）)]$")
EVIDENT = ("READY", "LEASED", "REVIEW", "REWORK")  # the states that follow the evidence
CHANGE = re.compile(rf"(T-\d{{2,}}) ({'|'.join(EVIDENT)})→({'|'.join(EVIDENT)})")
MADE_ON = re.compile(r"(?m)^產生時的 `next`：`([0-9a-f]{40})`。$")
PART = re.compile(r"(原因|解除|方案|下一步|條件)：[^。]*(?:。|$)")
FULL, WAITED = 3, timedelta(minutes=60)  # then a second auditor is called
RELEASE = "受審 head `{}`；CI `repo-gate` {}"  # the one wording of that line
# The items of the release list written by hand, each on its own line of the body. A request
# to the auditor, a pending note or NV in place of a value is no result (PR 376, 382, 389).
# written, not a placeholder, and not asked as a question; emphasis around a word changes nothing
VALUE = r"[ \t]*[*_~`]*(?!請|待|未|尚|NV|TBD)(?![^。；\n]*[？?])[^\s（*_~`]"
# the scan result is the word itself: followed by a stop, an explanation or nothing
PASSED = r"通過(?:\*\*)?(?=[。；]|（(?![*_~`]*(?:待|未|請|尚))|[ \t]*$)"
# Markdown: a quote's ">", a list item's marker, the opening of a fenced code block, and what
# decides how the rest of a line is read (an escaped character, a code span, a comment)
QUOTE = re.compile(r"(?: {0,3}> ?)*")
ITEM = re.compile(r"(?: *(?:[-+*]|\d{1,9}[.)]) +)+")
FENCE = re.compile(r" *(?:(`{3,})[^`]*|(~{3,}).*)")
MARK = re.compile(r"\\.|(`+)|<!--|<[pP][rR][eE](?![\w-])")
ENDS = {"<!--": re.compile("-->"), "<pre": re.compile(r"(?i)</pre\s*>")}
LISTED = (
    ("資料權利依據", re.compile(r"(?m)^- (?:\*\*)?資料權利依據(?:\*\*)?：" + VALUE)),
    ("秘密掃描：通過", re.compile(r"(?m)^- (?:\*\*)?秘密掃描：" + PASSED)),
    ("前版 `main` SHA", re.compile(r"(?m)^- 前版 `main`：[ \t]*`[0-9a-f]{40}`")),
    ("回復方式", re.compile(r"回復方式：" + VALUE)),
)


def risk(paths: Iterable[str]) -> str:
    """The highest level of any path; nothing changed counts as core, too."""
    levels = [next((level for rule, level in RISKS if re.fullmatch(rule, path)), CORE)
              for path in paths]
    return max(levels, key=(LOW, GENERAL, CORE).index, default=CORE)


def verdicts(comments: Sequence[dict[str, Any]], head: str, owner: str) -> tuple[str, int]:
    """(the auditor's last word on exactly this head, how often a head was sent back).

    A FAIL stands until the head changes. A line with two different words says neither.
    What lets a change in is held to more than what keeps it out: only a PASS must come
    from the owner's login through the audit app and name the head as such."""
    word, back = "", 0
    for comment in sorted(comments, key=lambda c: (c["created_at"], c["id"])):
        line = comment["body"].strip().split("\n")[0]
        found = set(VERDICT.findall(line))
        if comment["author_association"] != "OWNER" or not AUDITOR.match(line) or not found:
            continue
        said = found.pop() if len(found) == 1 else "NOT VERIFIED"
        named_heads = SHA.findall(line)
        if said == "PASS":
            app = (comment.get("performed_via_github_app") or {}).get("slug")
            if (comment.get("user") or {}).get("login") != owner or app != AUDIT_APP:
                continue
            named_heads = NAMED_HEAD.findall(line)
        back += said != "PASS"
        if word != "FAIL" and any(head.startswith(sha) for sha in named_heads):
            word = said
    return word, back


def visible(body: str | None) -> str:
    """What the page of `body` shows as text, line by line: no HTML comment and no code block
    (fenced, indented or <pre>), an unclosed one up to the end. Inline code stays. Where Markdown is
    not followed to the letter a line is dropped, which only asks for it to be written plainly."""
    out: list[str] = []
    fence, depth, inside = "", 0, 0  # the open fence, its quote depth and list column
    item, going, hidden = 0, False, ""  # list column, a paragraph runs on, the open tag
    for line in re.split(r"\r\n?|\n", body or ""):
        if fence:  # the quote it opened in is taken off; a ">" beyond that is part of the code
            quoted = re.match(rf"(?: {{0,3}}> ?){{{depth}}}", line)  # None: the quote ended
            rest = line[quoted.end():].expandtabs(4) if quoted else ""
            word, indent = rest.strip(), len(rest) - len(rest.lstrip())
            if quoted and (not word or indent >= inside):  # else its list item ended
                if indent <= inside + 3 and word.startswith(fence) and not word.strip(fence[0]):
                    fence = ""
                out.append("")
                continue
            fence = ""
        quoted = QUOTE.match(line)[0]
        text, kept = line[len(quoted):], ""
        rest = text.expandtabs(4)
        indent = len(rest) - len(rest.lstrip())
        if not hidden:
            if not going and indent >= item + 4:  # indented code
                out.append("")
                continue
            marker = ITEM.match(rest)
            if marker:
                item = len(marker[0])
            elif rest.strip() and not indent and not going:
                item = 0
            opened = FENCE.fullmatch(rest[len(marker[0]) if marker else 0:])
            if opened and (marker or indent <= item + 3):
                fence, depth = opened[1] or opened[2], quoted.count(">")
                inside = item if marker or indent >= item else 0
                going = False
                out.append("")
                continue
        at = 0
        while at < len(text):
            if hidden:
                end = ENDS[hidden].search(text, at)
                if not end:
                    break
                at, hidden = end.end(), ""
                continue
            mark = MARK.search(text, at)
            if not mark:
                kept += text[at:]
                break
            stop = mark.end()
            if mark[0].lower() in ENDS:
                kept, hidden = kept + text[at:mark.start()], mark[0].lower()
            else:
                closing = mark[1] and re.compile(rf"(?<!`){mark[1]}(?!`)").search(text, stop)
                stop = closing.end() if closing else stop
                kept += text[at:stop]
            at = stop
        going = bool(kept.strip()) and not kept.lstrip().startswith("#")
        out.append(quoted + kept)
    return "\n".join(out)


def release_gap(base: str, body: str | None, head: str, checks: Sequence[str | None]) -> str:
    """The line the body of a release into main still lacks; empty if none."""
    if base != "main":
        return ""
    result = "尚無結果" if not checks or None in checks else "、".join(sorted(set(checks)))
    line = RELEASE.format(head, result)
    return "" if line in visible(body) else line


def list_gap(base: str, body: str | None) -> list[str]:
    """The hand-written items of the release list the body of a release still lacks."""
    if base != "main":
        return []
    text = visible(body)
    return [name for name, written in LISTED if not written.search(text)]


def state(level: str, checks: Sequence[str | None], word: str,
          mergeable: bool | None = True, listed: bool = True) -> str:
    """`checks`: the conclusions of repo-gate on the head; None while it runs.
    `mergeable`: GitHub's answer for the head; a conflict sends it back, unknown waits.
    `listed`: nothing of the release list is missing (release_gap).
    A ruling still awaited cannot be read from here: L-A04 holds such a merge."""
    if mergeable is False or word not in ("", "PASS") or any(c not in (None, "success") for c in checks):
        return "REWORK"
    done = listed and mergeable is True and bool(checks) and all(c == "success" for c in checks)
    return "MERGE_READY" if done and (word == "PASS" or level == LOW) else "REVIEW"


def named(title: str, branch: str = "") -> list[str]:
    """The tasks a pull request works on: those its title builds, or else that of its branch."""
    title = re.sub(r"\s*\(#\d+\)$", "", title)
    lead, last = LEADING.match(title), CLOSING.search(title)
    built = check_repo.TASK.findall(lead[1] or lead[2]) if lead else []
    built += [item for item in re.split(r"\s*[、，,；／/]\s*", last[1] if last else "")
              if check_repo.TASK.fullmatch(item)]
    if built or RANGE.search(title):
        return list(dict.fromkeys(built))
    found = check_repo.TASK_BRANCH.match(branch)
    return [f"T-{found[1]}"] if found else []


def hint(number: int, title: str, branch: str = "") -> str:
    """What to say when a title mentions a task that does not count; empty if none does."""
    counted = named(title, branch)
    missed = [task for task in dict.fromkeys(check_repo.TASK.findall(title))
              if task not in counted]
    return (f"PR {number} 標題提到但不計：{'、'.join(missed)}（寫法見 GOVERNANCE 第 3 節）。"
            if missed else "")


def merged_tasks(subjects: Iterable[str]) -> set[str]:
    """The tasks named by the squash commits of pull requests."""
    return {task for subject in subjects if re.search(r"\(#\d+\)$", subject)
            for task in named(subject)}


def shown(text: str, leased: Collection[str], submitted: Mapping[str, str],
          merged: Collection[str] = ()) -> tuple[str, list[str], list[str]]:
    """(`text` with the state cells of open tasks made from the evidence, the cells that
    differ from what a person wrote, the READY tasks that next already names).

    The same evidence gives the same text again; without it the written state is back. A
    cell changed by hand since the last run is what was written from then on."""
    block = check_repo.GENERATED.search(text)
    last = {task: (own, wrote) for line in (block[0].splitlines() if block else ())
            if line.startswith(check_repo.REWRITTEN) for task, own, wrote in CHANGE.findall(line)}
    changes: list[str] = []
    landed: list[str] = []
    lines, section = text.split("\n"), ""
    for at, line in enumerate(lines):
        if line.startswith("#"):
            section = line
        if not line.startswith("|") or "已完成" in section or "施工中" in section:
            continue
        row = check_repo.cells(line)
        if len(row) != 11 or not check_repo.TASK.fullmatch(row[0]) or row[6] not in EVIDENT:
            continue
        task, now = row[0], row[6]
        own, wrote = last.get(task, (now, now))
        if wrote != now:
            own = now
        own = "READY" if own == "LEASED" else own  # nothing but a lease says LEASED
        new = "LEASED" if task in leased else submitted.get(task, own)
        if new != own:
            changes.append(f"{task} {own}→{new}")
        if new == "READY" and task in merged:
            landed.append(task)
        parts = line.split("|")
        parts[7] = f" {new} "
        lines[at] = "|".join(parts)
    return "\n".join(lines), changes, landed


def table(leases: Sequence[Sequence[str]], pulls: Sequence[Sequence[str]], base: str,
          changes: Sequence[str] = (), landed: Sequence[str] = ()) -> str:
    def rows(head: str, lines: Sequence[Sequence[str]]) -> list[str]:
        return [head, "|" + "---|" * (head.count("|") - 1),
                *(f"| {' | '.join(cell.replace('|', '／') for cell in line)} |" for line in lines)]
    return "\n".join([START, f"產生時的 `next`：`{base}`。", "", *rows("| ID | 代次 | 租約到期（UTC） | 施工者 |", leases), "",
                      *rows("| 待審與待整合 | 任務 | 稽核分級 | 狀態 | 送審（UTC） | 退修 |", pulls), "",
                      f"{check_repo.REWRITTEN}{'、'.join(changes) or '無'}。",
                      f"{check_repo.LANDED}{'、'.join(landed) or '無'}。", END])


def replaced(text: str, block: str) -> str:
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        raise ValueError(f"{NAME}: the generated part is not marked exactly once")
    return text[:text.index(START)] + block + text[text.index(END) + len(END):]


def beyond_status(old: str, new: str) -> str:
    """The first line of `new` that changes more than status; empty if none does."""
    def rest(text: str) -> list[str]:
        text = re.sub(r"(?m)^更新：\d{4}-\d\d-\d\d UTC。", "更新：", replaced(text, ""))
        return [line for line in text.splitlines() if not line.startswith((check_repo.STATS, check_repo.CLAIMS))]

    def fixed(line: str, moved: bool) -> list[str]:
        """The cells without what may change. A new state may add or drop whole parts."""
        row = check_repo.cells(line)
        row[7] = PART.sub(lambda part: "" if moved else f"{part[1]}：。"
                          if part[1] in ("原因", "下一步") else part[0], row[7])
        return row[:6] + row[7:]

    before, after = rest(old), rest(new)
    for one, two in zip(before, after):
        if one != two:
            rows = [check_repo.cells(line) for line in (one, two)]
            if not all(len(row) == 11 and check_repo.TASK.match(row[0]) for row in rows):
                return two
            names = [part[1] for part in PART.finditer(rows[1][7])]
            if len(names) != len(set(names)):  # a second 解除 beside the first
                return two
            parts = [dict((p[1], p[0]) for p in PART.finditer(row[7])) for row in rows]
            kept = all(parts[0][k] == parts[1][k] for k in ("解除", "方案", "條件")
                       if k in parts[0] and k in parts[1])
            moved = rows[0][6] != rows[1][6]
            if not kept or fixed(one, moved) != fixed(two, moved):
                return two
    return "" if len(before) == len(after) else "行數不同"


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


def unanswered(comments: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The chief's comments that no later acknowledgement names by id, oldest first. Only the
    owner's account counts: anyone can write a marker on a public repository."""
    ordered = sorted((c for c in comments if c["author_association"] == "OWNER"),
                     key=lambda c: c["id"])
    return [ruling for at, ruling in enumerate(ordered)
            if ruling["id"] > ANSWERED_BEFORE and CHIEF.match(ruling["body"] or "")
            and not any(ANSWER.match(later["body"] or "") and str(ruling["id"]) in later["body"]
                        for later in ordered[at + 1:])]


def holds(found: Iterable[dict[str, Any]]) -> bool:
    """Whether an unanswered ruling says to hold merging. Other notices do not (L-A00)."""
    return any(HOLD.search(c["body"]) for c in found)


def rulings(repo: str) -> tuple[bool, list[dict[str, Any]]]:
    """Never from memory or a summary: reads all of Issue #1. Says (whether it was read in
    full, the chief's comments still unanswered) and prints them."""
    total = json.loads(run("gh", "api", f"{repo}/issues/1"))["comments"]
    comments = pages(f"{repo}/issues/1/comments", 100)
    found = unanswered(comments)
    if len(comments) < total:
        print(f"Issue #1 未讀完：{len(comments)}／{total} 則，不可視為沒有新裁示。")
    else:
        print(f"Issue #1 已讀 {len(comments)}／{total} 則；L-A00 未具名回覆 {len(found)} 則。")
    for c in found:
        print(f"  {c['id']} {c['created_at']} {c['body'].strip().splitlines()[0][:80]}")
    return len(comments) >= total, found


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


CLAIM_ISSUE = 37  # where CLAIM and RELEASE lines are written


def claim_refusal(record: str, task: str) -> str:
    """Why `task` may not be claimed, from the task record on next; "" if it may.

    A WAIT or BLOCKED task is not refused: work ahead of its condition takes a lease."""
    state = check_repo.read_record(record).state.get(task)
    if state is None:
        return f"{task}: no row in the task record on next"
    if state in ("DONE", check_repo.RETIRED):
        return f"{task}: {state}"
    return ""


def readback_problem(line: str, task: str, generation: int, base: str, now: datetime) -> str:
    """What the CLAIM line as GitHub holds it gets wrong; "" if nothing (T-08 g80)."""
    claim = check_repo.LEASE_CLAIM.match(line)
    if not claim or claim[1] != task or int(claim[2]) != generation:
        return "task or generation differs"
    if f" base={base} " not in line:
        return "base differs"
    until = check_repo.LEASE_UNTIL.search(line)
    if not until:
        return "no end"
    if not now < datetime.strptime(until[1], "%Y-%m-%dT%H:%MZ") <= now + check_repo.MAX_LEASE:
        return "the end is past or too far"
    return ""


def claim_terms(record: str, task: str, note: str, comments: list[dict[str, Any]],
                locks: set[str], now: datetime) -> tuple[str, int]:
    """(why `task` may not be claimed, the generation to lock): the first is empty if it may."""
    taken = (re.fullmatch(rf"claude/lock-{task}-g([0-9]+)", name) for name in locks)
    generation = 1 + max((int(found[1]) for found in taken if found), default=0)
    if "RELEASE" in note.upper() or "釋放" in note:  # lease_problem reads the line as a release
        return "the note may not say RELEASE or 釋放", generation
    refusal = claim_refusal(record, task)
    if not refusal and not check_repo.lease_problem(task, comments, locks, now)[0]:
        refusal = f"{task}: already leased; release it first"
    return refusal, generation


def posted_problem(line: str, task: str, generation: int, base: str,
                   comments: list[dict[str, Any]], locks: set[str], now: datetime) -> str:
    """What keeps the posted CLAIM from holding the lease; "" if it holds it."""
    problem = readback_problem(line, task, generation, base, now)
    if problem:
        return problem
    problem, held = check_repo.lease_problem(task, comments, locks, now)
    return problem or ("" if held == line else "another CLAIM holds the task")


def lease_evidence(repo: str, task: str) -> tuple[list[dict[str, Any]], set[str], datetime]:
    locks = {line.split("refs/heads/")[-1] for line in run(
        "git", "ls-remote", "origin", f"refs/heads/claude/lock-{task}-g*").splitlines()}
    return (pages(f"{repo}/issues/comments?sort=created&direction=desc", 3), locks,
            datetime.now(timezone.utc).replace(tzinfo=None))


def submit_problem(task: str, changes: str, branch: str, head: str, remote: str,
                   pull: dict[str, Any]) -> str:
    """Why the work here is not what the pull request offers for audit; "" if it is."""
    if task not in named(pull["title"], branch) + named("", branch):
        return f"neither the title nor the branch of that pull request is of {task}"
    if changes:
        return "there are changes that are not committed"
    if remote != head:
        return "the branch on GitHub is not at this commit: push first"
    if pull["state"] != "open" or pull["head"]["ref"] != branch:
        return "that pull request is not open for this branch"
    return "" if pull["head"]["sha"] == head else "the pull request does not show this commit yet"


def submit(repo: str, task: str, number: str) -> int:
    """Give the lease back as handed in for audit, only if it was (L-A00 8307514544)."""
    if not (check_repo.TASK.fullmatch(task) and re.fullmatch("[1-9][0-9]*", number)):
        print("not recorded: give T-NN and the number of the pull request")
        return 2
    try:
        branch, head = run("git", "branch", "--show-current"), run("git", "rev-parse", "HEAD")
        remote = run("git", "ls-remote", "origin", f"refs/heads/{branch}").split("\t")[0]
        problem = submit_problem(task, run("git", "status", "--porcelain"), branch, head, remote,
                                 json.loads(run("gh", "api", f"{repo}/pulls/{number}")))
        why, held = check_repo.lease_problem(task, *lease_evidence(repo, task))
        if problem or why:
            print(f"not recorded: {problem or why}")
            return 1
        generation = check_repo.LEASE_CLAIM.match(held)[2]
        run("gh", "api", f"{repo}/issues/{CLAIM_ISSUE}/comments", "-f",
            f"body=[L-A04][RELEASE] {task} gen={generation} head={head}（已送審 PR {number}；"
            "提交、遠端分支與 PR head 回讀一致）\n\n---\n"
            "_Generated by [Claude Code](https://claude.ai/code)_\n")
        if not check_repo.lease_problem(task, *lease_evidence(repo, task))[0]:
            raise ValueError
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f"not confirmed ({type(error).__name__}): read issue #{CLAIM_ISSUE} and the pull request")
        return 1
    print(f"handed in: {task} g{generation} PR {number} head={head}")
    return 0


def claim(repo: str, task: str, role: str, note: str) -> int:
    if not (check_repo.TASK.fullmatch(task) and re.fullmatch(r"L-A[0-9]{2}", role)
            and note.strip() and "\n" not in note):
        print("not claimed: give T-NN, L-AXX and a one-line note")
        return 2

    run("git", "fetch", "-q", "origin", "next")
    comments, locks, now = lease_evidence(repo, task)
    refusal, generation = claim_terms(run("git", "show", f"origin/next:{NAME}"), task, note,
                                      comments, locks, now)
    if refusal:
        print(f"not claimed: {refusal}")
        return 1
    empty = run("git", "hash-object", "-t", "tree", os.devnull)
    lock = run("git", "commit-tree", empty, "-m",
               f"lock {task}-g{generation} {now.isoformat()} {os.urandom(8).hex()}")
    base = run("git", "rev-parse", "origin/next")
    end = now + check_repo.MAX_LEASE - timedelta(minutes=1)
    body = (f"[L-A04][CLAIM] L-A04（代 {role}） {task} gen={generation} base={base} "
            f"until={end:%Y-%m-%dT%H:%MZ}（{note.strip()}）\n\n---\n"
            "_Generated by [Claude Code](https://claude.ai/code)_\n")
    try:
        # Refused if the name exists: someone else holds this generation.
        run("git", "push", "-q", "origin", f"{lock}:refs/heads/claude/lock-{task}-g{generation}")
        posted = int(json.loads(run("gh", "api", f"{repo}/issues/{CLAIM_ISSUE}/comments",
                                    "-f", f"body={body}"))["id"])
        held = json.loads(run("gh", "api", f"{repo}/issues/comments/{posted}"))["body"]
        problem = posted_problem(held.split("\n")[0].strip(), task, generation, base,
                                 *lease_evidence(repo, task))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f"not confirmed ({type(error).__name__}): lock g{generation} may be used and a CLAIM "
              f"posted; read issue #{CLAIM_ISSUE} before any work")
        return 1
    if problem:
        print(f"CLAIM {posted} does not hold ({problem}): correct it before any work")
        return 1
    print(f"claimed: {task} g{generation} base={base[:12]} until={end:%H:%MZ} comment={posted}")
    return 0


def pull_row(repo: str, pull: dict[str, Any]) -> list[str]:
    number, head = pull["number"], pull["head"]["sha"]
    files = pages(f"{repo}/pulls/{number}/files")
    level = risk(p for f in files for p in (f["filename"], f.get("previous_filename")) if p)
    word, back = verdicts(pages(f"{repo}/issues/{number}/comments"), head,
                          pull["base"]["repo"]["owner"]["login"])
    runs = json.loads(run("gh", "api", f"{repo}/commits/{head}/check-runs?per_page=100"))
    checks = [c["conclusion"] for c in runs["check_runs"] if c["name"] == "repo-gate"]
    commit = json.loads(run("gh", "api", f"{repo}/git/commits/{head}"))["committer"]["date"]
    tasks = "、".join(named(pull["title"], pull["head"]["ref"])) or "—"
    missed = hint(number, pull["title"], pull["head"]["ref"])
    if missed:
        print(missed)
    single = json.loads(run("gh", "api", f"{repo}/pulls/{number}"))  # the list omits it
    missing = release_gap(pull["base"]["ref"], single["body"], head, checks)
    if missing:
        print(f"PR {number} 發布清單缺本 head 的受審 head 與 CI 結果，請貼進 PR 本文：{missing}")
    lacking = list_gap(pull["base"]["ref"], single["body"])
    if lacking:
        print(f"PR {number} 發布清單缺欄或沒有結果（格式見 PR 範本）：{'、'.join(lacking)}")
    return [f"PR {number}", tasks, level,
            state(level, checks, word, single["mergeable"], not (missing or lacking)),
            max(pull["created_at"], commit), str(back)]


def ours(pull: dict[str, Any], bases: Sequence[str] = ("next",)) -> bool:
    """Anyone can open a pull request: only a finished one from this repository counts.
    Merging takes only the default base; the listing also shows a release into main."""
    return (pull["state"] == "open" and pull["base"]["ref"] in bases and not pull["draft"]
            and (pull["head"]["repo"] or {}).get("id") == pull["base"]["repo"]["id"])


def pulls(repo: str) -> list[list[str]]:
    return [pull_row(repo, pull) for pull in pages(f"{repo}/pulls?state=open")
            if ours(pull, ("next", "main"))]


def second_auditor(rows: Sequence[Sequence[str]], now: datetime) -> str:
    waiting = [datetime.strptime(row[4], "%Y-%m-%dT%H:%M:%SZ") for row in rows
               if row[3] == "REVIEW"]
    if len(waiting) >= FULL or any(now - since > WAITED for since in waiting):
        return "待審過多或過久：加派第二稽核者。"
    return ""


def rewrite(repo: str) -> None:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    rows, path = pulls(repo), ROOT / NAME
    text, base = path.read_text(encoding="utf-8"), run("git", "rev-parse", "origin/next")
    sent = run("git", "show", f"{base}:{NAME}") + "\n"
    held = leases(repo, now)
    submitted = {task: "REWORK" if row[3] == "REWORK" else "REVIEW"  # the newest one says
                 for row in sorted(rows, key=lambda row: int(row[0].split()[1]))
                 for task in check_repo.TASK.findall(row[1])}
    merged = merged_tasks(run("git", "log", "--format=%s", base).splitlines())
    text, changes, landed = shown(text, {row[0] for row in held}, submitted, merged)
    for made_on in (*MADE_ON.findall(sent), base):  # nothing new: the same text as before
        path.write_text(replaced(text, table(held, rows, made_on, changes, landed)),
                        encoding="utf-8")
        check_repo.write_stats(path)
        if path.read_text(encoding="utf-8") == sent:
            break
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


def newest() -> bool:
    """Whether HEAD is next as it is now and the text was made from it: an older copy would
    undo what others wrote. A pull request that changed the record leaves its mark as it is."""
    run("git", "fetch", "-q", "origin", "next")
    base = run("git", "rev-parse", "origin/next")
    known = {*MADE_ON.findall(run("git", "show", f"{base}:{NAME}")), base}
    mine = set(MADE_ON.findall((ROOT / NAME).read_text(encoding="utf-8")))
    if run("git", "rev-parse", "HEAD") == base and mine <= known:
        return True
    print("not sent: an older copy. Never git reset. Drop it and edit again: "
          f"git checkout -- {NAME} && git checkout --detach origin/next")
    return False


def push() -> int:
    if not newest():
        return 1
    changed = run("git", "diff", "--name-only", "origin/next").splitlines()
    changed += run("git", "ls-files", "--others", "--exclude-standard").splitlines()
    if changed != [NAME]:
        print(f"not sent: {'nothing changed' if not changed else '、'.join(changed)}")
        return 0 if not changed else 1
    beyond = beyond_status(run("git", "show", f"origin/next:{NAME}"),
                           (ROOT / NAME).read_text(encoding="utf-8").strip())
    if beyond:
        print(f"not sent: more than status, needs a pull request: {beyond[:80]}")
        return 1
    if subprocess.run([sys.executable, "tools/check_repo.py"], cwd=ROOT, timeout=120).returncode:
        return 1
    tree = tree_with("origin/next", run("git", "hash-object", "-w", NAME))
    commit = send(tree, run("git", "rev-parse", "origin/next"),
                  "狀態同步（tools/status.py，只改 CHECKPOINT）\n\n" + trailers("origin/next"))
    run("git", "reset", "-q", commit)  # the files are already the same
    print(f"next={commit}")
    return 0


def merge(repo: str, number: str) -> int:
    pull = json.loads(run("gh", "api", f"{repo}/pulls/{int(number)}"))
    if not ours(pull):
        print("not merged: closed, a draft, another base or another repository")
        return 1
    row, head = pull_row(repo, pull), pull["head"]["sha"]
    if row[3] != "MERGE_READY":
        print(f"not merged: {row[3]}")
        return 1
    run("git", "fetch", "-q", "origin", "next", head)
    base = run("git", "merge-base", "origin/next", head)
    since = run("git", "diff", "--name-only", base, "origin/next").splitlines()
    changed = run("git", "diff", "--name-only", base, head).splitlines()
    if set(since) - {NAME} or (since and NAME in changed):  # status alone may have moved on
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
    if len(arguments) == 4 and arguments[0] == "--claim":
        return claim(repository(), *arguments[1:])
    if len(arguments) == 3 and arguments[0] == "--submit":
        return submit(repository(), *arguments[1:])
    if list(arguments) == ["--rulings"]:
        complete, found = rulings(repository())
        return 0 if complete and not found else 1
    if len(arguments) == 2 and arguments[0] == "--merge":
        repo = repository()
        complete, found = rulings(repo)
        if not complete or holds(found):
            print("not merged: the rulings were not all read, or one says to hold")
            return 1
        return merge(repo, arguments[1])
    if list(arguments) not in ([], ["--push"]):
        print(__doc__)
        return 2
    if arguments and not newest():
        return 1
    rulings(repository())  # shown only: syncing the status is not held by a message
    rewrite(repository())
    return push() if arguments else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

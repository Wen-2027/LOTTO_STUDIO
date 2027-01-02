"""Repository gate: file allowlist, document limits, local links, secrets, session links/IDs,
leftover merge conflict markers.

Standard library only. Checks git-tracked files; exit code 1 on any violation.
It also holds the D-089 freeze: see tests/pending_real_data/README.md.
It is a safety net, not a secret scanner: only commit messages are read from
history, and draw data pasted into an allowed text file is not detected.

CHECKPOINT.md is the one task record (D-078): its counts are computed here, never typed.
After changing a task: python3 tools/check_repo.py --write

Before writing files, and once per clone so that git itself refuses a commit without a lease:
python3 tools/check_repo.py --lease [T-NN] ; python3 tools/check_repo.py --install-hook
python3 tools/check_repo.py --block BASE  (a pull request into next leaves the generated block alone)
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

LINE_LIMITS: dict[str, int] = {
    "README.md": 100,
    "AGENTS.md": 80,
    "CONSTITUTION.md": 60,
    "GOVERNANCE.md": 150,
    "AGENT_ASSIGNMENT.md": 80,
    "SPEC.md": 400,
    "BLUEPRINT.md": 150,
    "ARCHITECTURE.md": 250,
    "UI_UX.md": 200,
    "CHECKPOINT.md": 120,  # D-040: the full task pool lives here
    "DECISION_LOG.md": 300,
}
# tools/status.py rewrites this block and it grows with open leases and PRs, so it is not counted.
GENERATED = re.compile(r"(?ms)^<!-- 以下由 tools/status\.py 產生，不手改 -->$.*?^<!-- 產生結束 -->$")
GENERATED_MARK = re.compile(r"(?m)^<!-- (?:以下由 tools/status\.py 產生，不手改|產生結束) -->$")
# What git leaves at the start of a line. A bare ======= is not listed: it is also a setext heading
# underline, and in an unresolved conflict the other markers stand beside it.
CONFLICT = re.compile(r"(?m)^(?:<{7}|\|{7}|>{7}) ")
REQUIRED: tuple[str, ...] = (
    *LINE_LIMITS,
    ".gitignore",
    ".claude/settings.json",
    ".github/pull_request_template.md",
    ".github/workflows/ci.yml",
    "tools/check_repo.py",
    "tools/status.py",
)
# Allowlist: anything else needs a reviewed change here (CONSTITUTION 1, 5, 10).
ALLOWED_SUFFIXES: frozenset[str] = frozenset({".md", ".py", ".yml", ".yaml", ".toml"})
ALLOWED_FILES: frozenset[str] = frozenset(
    {".gitignore", ".claude/settings.json", "requirements.txt", "packages.txt", "uv.lock",
     "deploy/nas/backup_task.ps1", "src/lotto_studio/ui/remote.js",
     "src/lotto_studio/ui/passkey_probe.js", "src/lotto_studio/ui/device_store.js",
     "src/lotto_studio/ui/copy_button.js"}
)
REQUIRED_DENY: frozenset[str] = frozenset({"mcp__Gemini", "mcp__Zapier"})
SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{30,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{30,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"AIza[0-9A-Za-z_-]{35}"),
    re.compile(r"xox[abprs]-[0-9A-Za-z-]{20,}"),
    re.compile(r"eyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}"),
    re.compile(r"(?i)(api[_-]?key|password|secret|token)[\"']?\s*[:=]\s*[\"'][^\"'\s]{12,}[\"']"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)[?&](api[_-]?key|access_token|token|secret|password)=[A-Za-z0-9_-]{12,}"),
    # user:password@ inside a URL; placeholders such as ${VAR} or <password> are not secrets.
    re.compile(
        r"://[^\s/?#@:\"'`]*:(?!(?:\$\{\w+\}|\$\w+|<[^<>\s@]*>|\{\w+\}|\*+)@)[^\s/?#@\"'`]+@"
    ),
)
# Installers read these files: there any http(s) user info is a credential, token-only included.
DEPENDENCY_FILES: frozenset[str] = frozenset({"requirements.txt", "packages.txt", "uv.lock"})
DEPENDENCY_USERINFO = re.compile(r"(?i)https?://(?!\$\{\w+\}(?::\$\{\w+\})?@)[^\s/?#]*@")
# Unquoted values are only unambiguous in config files; in Python they would match code.
CONFIG_SUFFIXES: frozenset[str] = frozenset({".yml", ".yaml", ".toml"})
# Linear time: the indent/dash prefix has one viable end, and the key is looked up once from there.
UNQUOTED_SECRET = re.compile(
    r"(?im)^[ \t-]*(?![ \t-])(?=[\w.-]*?(?:api[_-]?key|password|secret|token))[\w.-]+"
    r"[ \t]*[:=][ \t]*(?![$<{\[\"'])[^\s#\"']{12,}"
)
LINK = re.compile(r"\]\(\s*<?([^)\s>]+)")
FENCE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)
SESSION_LINK = re.compile(r"(?i)claude\.ai/code/session_[0-9a-z]+")
# Bare ID (D-011): a long token containing a digit, so names such as session_state pass.
SESSION_ID = re.compile(r"(?i)(?:session|cse)_(?=[a-z]*[0-9])[0-9a-z]{16,}")
# Published before D-011; history is not rewritten. Never extend without an Owner ruling.
KNOWN_LINK_COMMITS: frozenset[str] = frozenset(
    {
        "3e30a74ccebfd91fde5f4c5e582c2033f37ff9d0",
        "c6a8c57851eb4c95bd1b0d1a85b5e3a3ca2547f0",
    }
)
# CHECKPOINT task record. The words before the colons are fixed: they are what is checked.
STATES: tuple[str, ...] = ("DONE", "LEASED", "REWORK", "REVIEW", "READY", "WAIT", "BLOCKED")
TASK = re.compile(r"T-\d{2,}")
DEPENDS = re.compile(r"依賴：((?:T-\d{2,}、?)+|無)。")
BLOCKED_FIELDS: tuple[str, ...] = ("原因", "解除", "方案", "下一步")
RETIRED = "併入或取消"
STATS = "統計（自動產生）："
# What status.py moves (leases, pull requests) has a line of its own, a blank line away from the
# task counts that branches change: adjacent lines conflict in a merge (pull request 401).
CLAIMS = "認領（自動產生）："
# Two lines of the generated part: what tools/status.py changed, and what it saw in next.
REWRITTEN = "狀態欄由本工具改寫（原值→現值）："
LANDED = "READY 但 `next` 已有併入紀錄（待核對 DONE 或剩餘工作，不計可領）："
# One construction line of the 「施工線」 sentence: its letter, a title, its tasks.
WORK_LINE = re.compile(
    r"(?:^|[；：])\s*([甲乙丙丁戊己庚辛壬癸])\s[^；：]*?((?:T-\d{2,}[、，]?)+)")
LAST_TASK = re.compile(r"(?m)^任務編號：T-01～T-(\d{2,})")  # typed, so that no task can vanish
# The usual ways to write a count by hand, anywhere in the file; not every wording.
TYPED_COUNT = re.compile(
    rf"(?:{'|'.join(STATES)})`?\s*[:：]?\s*\d+|(?<![\w-])\d+\s*[項個件]?\s*`?(?:{'|'.join(STATES)})"
    r"|完成率\D{0,6}\d|(?:已完成|待審|待辦|阻塞|有效|任務)\s*[:：]?\s*(?:共\s*)?\d+\s*[項個件號]|共\s*\d+\s*號")
NOTHING: frozenset[str] = frozenset({"", "—", "-", "－", "無", "待定", "未定", "暫無", "TBD", "N/A"})
MAX_LEASE = timedelta(hours=2)
LEASE_CLAIM = re.compile(r"\[L-A[0-9]{2}\]\[CLAIM\] [^\n]*?(?<![0-9A-Za-z])(T-[0-9]{2,}) gen=([0-9]+)\b")
ACK_LINE = re.compile(r"\[L-A[0-9]{2}\]\[ACK\]")  # an answer to a ruling may mention a release
LEASE_UNTIL = re.compile(r"until=(\d{4}-\d\d-\d\dT\d\d:\d\dZ)")
TASK_BRANCH = re.compile(r"claude/t(\d{2,})-")
HOOK = "#!/bin/sh\nexec python3 tools/check_repo.py --lease\n"
MAX_BYTES = 200_000
MAX_TOTAL_BYTES = 5_000_000
# D-089: checks that need real data are kept here, never run; their product files are frozen.
PENDING = "tests/pending_real_data"
ORIGINAL = "frozen_"
SECOND = ORIGINAL + "g8_"  # a second copy of one file: lists only what the first lacks
FREEZE_ROW = re.compile(r"\| (\S+) \| ([0-9a-f]{64}) \|([^|]*)\|")
REPLACED = "已有替代"
# The README repeats the register in numbers. A replacement counts in 「原樣執行」 if it names no
# other check or its heading says one of these (T-92: L-A07, PR 293); else it is 「另寫替代」.
AS_ORIGINAL = ("同一檢查原樣", "T-92")
PARTIAL, NOT_RUN = ("未驗（部分）",), ("未驗（部分替代", "未驗：未執行")
KINDS = ("原樣執行", "另寫替代", "縮減版", "未執行")  # the order of the columns of the total
FILE_ROW = re.compile(
    rf"\| ({ORIGINAL}\S+?\.py)(?:（另有 (\d+) 項另寫替代）)? \| (\d+) \| (\d+) \| (\d+) \|")
SCOPE_ROW = re.compile(r"\| ([^|]+?) \| (\d+) \| (\d+) \| (\d+) \| (\d+) \| (\d+) \|")
TOTAL = "清冊合計"
UNRUN = re.compile(r"未驗（縮減版加未執行）合計 (\d+) 項")
UNVERIFIED = ("protection is unverified (D-089); change the hash only with a stated reason "
              "and an independent audit")


def tracked_files(root: Path) -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=root, check=True, capture_output=True, timeout=60
    ).stdout
    return [root / name for name in out.decode("utf-8", "surrogateescape").split("\0") if name]


def has_session_reference(text: str) -> bool:
    return bool(SESSION_LINK.search(text) or SESSION_ID.search(text))


def scan_messages(log: str) -> list[str]:
    """Scan `git log -z --format=%H%n%B` output for session links and IDs."""
    errors: list[str] = []
    for record in filter(None, log.split("\0")):
        sha, _, message = record.partition("\n")
        if sha not in KNOWN_LINK_COMMITS and has_session_reference(message):
            errors.append(f"commit {sha[:7]}: session link or ID in message")
    return errors


def commit_log(root: Path) -> str:
    out = subprocess.run(
        ["git", "log", "-z", "--format=%H%n%B"],
        cwd=root, check=True, capture_output=True, timeout=60,
    ).stdout
    return out.decode("utf-8", "replace")


def is_allowed(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1].lower()
    if rel.lower().startswith("data/") or name.startswith(".env") or name == "secrets.toml":
        return False
    return rel in ALLOWED_FILES or Path(rel).suffix.lower() in ALLOWED_SUFFIXES


def check_links(root: Path, path: Path, rel: str, text: str) -> list[str]:
    errors: list[str] = []
    for target in LINK.findall(FENCE.sub("", text)):
        if "://" in target or target.startswith(("#", "mailto:")):
            continue
        local = target.split("#", 1)[0]
        if not local:
            continue
        resolved = (path.parent / local).resolve()
        if not resolved.is_relative_to(root.resolve()) or not resolved.exists():
            errors.append(f"{rel}: broken link {target}")
    return errors


def hand_written(text: str) -> str:
    """CHECKPOINT without its generated block, only if it has exactly one pair of marker lines."""
    return GENERATED.sub("", text) if len(GENERATED_MARK.findall(text)) == 2 else text


def check_file(root: Path, path: Path) -> list[str]:
    rel = path.relative_to(root).as_posix()
    if not is_allowed(rel):
        return [f"{rel}: file type or location not allowed"]
    if path.is_symlink() or not path.is_file():
        return [f"{rel}: not a regular file"]
    if path.stat().st_size > MAX_BYTES:
        return [f"{rel}: larger than {MAX_BYTES} bytes"]
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return [f"{rel}: not UTF-8 text"]

    errors = [f"{rel}: possible secret" for p in SECRET_PATTERNS if p.search(text)]
    if path.suffix.lower() in CONFIG_SUFFIXES and UNQUOTED_SECRET.search(text):
        errors.append(f"{rel}: possible secret")
    if rel in DEPENDENCY_FILES and DEPENDENCY_USERINFO.search(text):
        errors.append(f"{rel}: credentials in dependency URL")
    if has_session_reference(text):
        errors.append(f"{rel}: session link or ID")
    conflict = CONFLICT.search(text)
    if conflict:
        number = text.count("\n", 0, conflict.start()) + 1
        errors.append(f"{rel}: merge conflict marker at line {number}")
    limit = LINE_LIMITS.get(rel)
    lines = len((hand_written(text) if rel == "CHECKPOINT.md" else text).splitlines())
    if limit is not None and lines > limit:
        errors.append(f"{rel}: {lines} lines exceeds limit {limit}")
    if path.suffix.lower() == ".md":
        errors += check_links(root, path, rel, text)
    return errors


def check_settings(root: Path) -> list[str]:
    path = root / ".claude" / "settings.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        deny = set(data["permissions"]["deny"])
    except (OSError, ValueError, KeyError, TypeError):
        return [".claude/settings.json: unreadable or missing permissions.deny"]
    missing = sorted(REQUIRED_DENY - deny)
    errors = [f".claude/settings.json: deny list lost {m}" for m in missing]
    attribution = data.get("attribution")
    if not isinstance(attribution, dict) or attribution.get("sessionUrl") is not False:
        errors.append(".claude/settings.json: attribution.sessionUrl must be false")
    return errors


def cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


@dataclass
class Record:
    """What the lines of the task record say; `errors` is what a line shows by itself."""
    errors: list[str] = field(default_factory=list)
    state: dict[str, str] = field(default_factory=dict)
    depends: dict[str, list[str]] = field(default_factory=dict)
    leases: list[str] = field(default_factory=list)
    pulls: list[tuple[str, list[str]]] = field(default_factory=list)  # (state, tasks), status.py
    conditional: set[str] = field(default_factory=set)  # these wait for something not a task

    def add(self, task: str, value: str) -> None:
        if task in self.state:
            self.errors.append(f"{task}: listed more than once")
        self.state[task] = value


def row_errors(task: str, row: list[str]) -> list[str]:
    """What one open row of 11 cells says wrong by itself."""
    errors: list[str] = []
    if row[6] not in STATES or row[6] == "DONE":  # finished ones have their own table
        errors.append(f"{task}: state {row[6]!r} not allowed here")
    if not re.search(r"L-A\d\d|Owner", row[5]):
        errors.append(f"{task}: nobody is responsible")
    if not DEPENDS.match(row[7]):
        errors.append(f"{task}: does not start with 依賴：T-…。 or 依賴：無。")
    if row[6] == "BLOCKED":
        said = {name: re.search(rf"{name}：([^。；]*)", row[7]) for name in BLOCKED_FIELDS}
        errors += [f"{task}: BLOCKED without {name}" for name, words in said.items()
                   if not words or words[1].strip() in NOTHING]
    return errors


def read_open(record: Record, task: str, row: list[str]) -> None:
    if len(row) != 11:
        record.errors.append(f"{task}: {len(row)} columns instead of 11")
        return
    record.add(task, row[6])
    record.errors += row_errors(task, row)
    found = DEPENDS.match(row[7])
    record.depends[task] = TASK.findall(found[1]) if found else []
    if row[6] == "WAIT" and "條件：" in row[7]:
        record.conditional.add(task)


def read_record(text: str) -> Record:
    """The tables of the record, line by line: open tasks, finished ones, leases, PRs."""
    record = Record()
    section = ""
    for line in FENCE.sub("", text).splitlines():
        typed = None if line.startswith((STATS, CLAIMS)) else TYPED_COUNT.search(line)
        if typed:
            record.errors.append(f"typed task count: {typed[0]}")
        if line.startswith("#"):
            section = line
        elif not line.startswith("|"):
            continue
        elif "已完成" in section:
            row = cells(line)
            if len(row) == 2 and (row[0] == RETIRED or re.match(r"M\d", row[0])):
                for task in TASK.findall(row[1]):
                    record.add(task, RETIRED if row[0] == RETIRED else "DONE")
        elif "施工中" in section and line.startswith("| PR "):
            row = cells(line)
            record.pulls.append((row[3], TASK.findall(row[1])))
        elif TASK.match(cells(line)[0]):
            row = cells(line)
            task = TASK.match(row[0])[0]
            if "施工中" in section:
                record.leases.append(task)
            else:
                read_open(record, task, row)
    return record


def dependency_errors(state: dict[str, str], depends: dict[str, list[str]],
                      conditional: set[str]) -> list[str]:
    errors: list[str] = []
    for task, needed in depends.items():
        errors += [f"{task}: depends on {other}, which is not an active task"
                   for other in needed if state.get(other, RETIRED) == RETIRED]
        unmet = [other for other in needed if state.get(other) != "DONE"]
        if state[task] in ("LEASED", "REWORK", "REVIEW", "READY") and unmet:
            errors.append(f"{task}: {state[task]} but {unmet[0]} is not DONE")
        if state[task] == "WAIT" and not unmet and task not in conditional:
            errors.append(f"{task}: WAIT for nothing: READY, or name the 條件：")
    return errors


def circle_errors(depends: dict[str, list[str]]) -> list[str]:
    errors: list[str] = []
    for task in depends:  # a circle never opens
        reached, queue = set(), list(depends[task])
        while queue:
            other = queue.pop()
            if other not in reached:
                reached.add(other)
                queue += depends.get(other, [])
        if task in reached:
            errors.append(f"{task}: depends on itself")
    return errors


def lease_errors(state: dict[str, str], depends: dict[str, list[str]],
                 leases: list[str]) -> list[str]:
    errors: list[str] = []
    if len(set(leases)) != len(leases):  # no fixed number of lines since D-107
        errors.append("leases: one task twice")
    errors += [f"{task}: leased but not open" for task in leases if task not in depends]
    errors += [f"{task}: LEASED without a lease" for task, value in state.items()
               if value == "LEASED" and task not in leases]
    errors += [f"{task}: REVIEW holds no lease" for task in leases
               if state.get(task) == "REVIEW"]
    return errors


def number_errors(text: str, state: dict[str, str]) -> list[str]:
    """Every number up to the 任務編號 line is listed, and none beyond it."""
    errors: list[str] = []
    numbers = {int(task[2:]) for task in state}
    last = [int(n) for n in LAST_TASK.findall(text)]
    if len(last) != 1:
        errors.append("needs one line 任務編號：T-01～T-…")
    wanted = set(range(1, last[0] + 1)) if last else set()
    errors += [f"T-{n:02d}: missing" for n in sorted(wanted - numbers)]
    errors += [f"T-{n:02d}: beyond the 任務編號 line" for n in sorted(numbers - wanted)]
    return errors


def count_line(text: str, record: Record) -> str:
    """The two statistics lines that the record should carry, a blank line between them."""
    count = {name: list(record.state.values()).count(name) for name in (*STATES, RETIRED)}
    valid = sum(count[name] for name in STATES)
    rate = f"{count['DONE'] / valid:.1%}" if valid else "—"
    stats = (STATS + "、".join(f"{name} {count[name]}" for name in STATES)
             + f"；有效 {valid}（另{RETIRED} {count[RETIRED]}）；完成率 {rate}，不代表產品可用程度。")
    claims = claimable(text, record.state, record.depends, record.leases, record.pulls)
    return f"{stats}\n\n{CLAIMS}{claims}"


def check_tasks(text: str) -> tuple[list[str], str]:
    """(errors, the counts line) of the task record: open tasks, finished ones, leases."""
    record = read_record(text)
    errors = (record.errors
              + dependency_errors(record.state, record.depends, record.conditional)
              + circle_errors(record.depends)
              + lease_errors(record.state, record.depends, record.leases)
              + number_errors(text, record.state))
    stats = count_line(text, record)
    written = [line for line in text.splitlines() if line.startswith((STATS, CLAIMS))]
    if written != stats.split("\n\n") or stats not in text:
        errors.append("counts do not match the tasks: run python3 tools/check_repo.py --write")
    return [f"CHECKPOINT.md: {error}" for error in errors], stats


def claimable(text: str, state: dict[str, str], depends: dict[str, list[str]],
              leases: list[str], pulls: list[tuple[str, list[str]]]) -> str:
    """What can be taken now, per construction line, and what waits for audit or repair.

    A pull request counts once; a task in REVIEW or REWORK without one counts by itself."""
    submitted = {task for _, tasks in pulls for task in tasks}
    generated = GENERATED.search(text)
    landed = {task for line in (generated[0].splitlines() if generated else ())
              if line.startswith(LANDED) for task in TASK.findall(line)}
    ready = [task for task, value in state.items()
             if value == "READY" and task not in leases and task not in submitted
             and all(state.get(other) == "DONE" for other in depends.get(task, []))]
    free = [task for task in ready if task not in landed]
    lines = {name: TASK.findall(tasks)
             for sentence in text.splitlines() if sentence.startswith("施工線")
             for name, tasks in WORK_LINE.findall(sentence)}
    parts = [f"{name} {sum(task in tasks for task in free)}" for name, tasks in lines.items()]
    outside = sum(not any(task in tasks for tasks in lines.values()) for task in free)
    if lines and outside:
        parts.append(f"未列線 {outside}")

    def total(name: str) -> int:
        alone = [task for task, value in state.items() if value == name and task not in submitted]
        return sum(word == name for word, _ in pulls) + len(alone)

    return (f"可領 READY {len(free)}" + (f"（{'、'.join(parts)}）" if parts else "")
            + f"，另已有併入紀錄待核對 {len(ready) - len(free)}；待審 {total('REVIEW')}、"
            f"已過閘未併（MERGE_READY）{sum(word == 'MERGE_READY' for word, _ in pulls)}、"
            f"退修 {total('REWORK')}。")


def write_stats(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    stats = check_tasks(text)[1]
    text = re.sub(rf"\n+{CLAIMS}[^\n]*", "", text)
    path.write_text(re.sub(rf"(?m)^{STATS}.*$", lambda _: stats, text), encoding="utf-8")


def lease_problem(task: str, comments: list[dict[str, object]], locks: set[str],
                  now: datetime) -> tuple[str, str]:
    """(why `task` may not be worked on now, the CLAIM line that holds it): one is empty.

    A CLAIM must be exact; any first line but an ACK that names the task and says it is
    released ends it, and the generation held until then cannot be claimed again.
    Only the owner's account counts: anyone can comment on a public repository."""
    named = re.compile(rf"(?<![0-9A-Za-z]){task}(?![0-9])(?: ?(?:gen=|g)([0-9]+))?", re.IGNORECASE)
    released: set[int] = set()
    newest: tuple[datetime, str, int] | None = None  # the CLAIM, until something releases it
    seen = False
    for comment in sorted(comments, key=lambda c: (str(c["created_at"]), int(str(c.get("id", 0))))):
        line = str(comment["body"]).strip().split("\n")[0].strip()
        if comment.get("author_association") != "OWNER":
            continue
        claim = LEASE_CLAIM.match(line)
        if ACK_LINE.match(line) and "[RELEASE]" not in line.upper():
            continue
        if "RELEASE" in line.upper() or "釋放" in line:
            generations = [found[1] for found in named.finditer(line)]
            released |= {int(g) for g in generations if g}
            if generations and newest:
                released.add(newest[2])
                newest = None
        elif claim and claim[1] == task:
            seen = True
            made = datetime.strptime(str(comment["created_at"]), "%Y-%m-%dT%H:%M:%SZ")
            newest = made, line, int(claim[2])
    if not newest:
        return ("released: take the next lock and CLAIM first" if seen or released
                else "no CLAIM found"), ""
    made, line, generation = newest
    if generation in released:
        return f"g{generation} was released before: take the next lock and CLAIM first", ""
    until = LEASE_UNTIL.search(line)
    end = datetime.strptime(until[1], "%Y-%m-%dT%H:%MZ") if until else made
    if end <= now:
        return f"the CLAIM of g{generation} has expired or names no end", ""
    if end - made > MAX_LEASE:
        return f"the CLAIM of g{generation} is longer than {MAX_LEASE}", ""
    taken = {int(lock.rsplit("-g", 1)[1]) for lock in locks
             if re.fullmatch(rf"claude/lock-{task}-g[0-9]+", lock)}
    if generation not in taken:
        return f"g{generation} was claimed without its lock", ""
    if generation != max(taken):
        return f"g{generation} is an old generation: g{max(taken)} is locked", ""
    return "", line


def block_changed(before: str, after: str) -> bool:
    """Whether the block tools/status.py writes in CHECKPOINT.md differs between two texts."""
    old, new = GENERATED.search(before), GENERATED.search(after)
    return (old[0] if old else None) != (new[0] if new else None)


def block_problem(root: Path, base: str, staged: bool = False) -> str:
    """Why this branch may not carry its CHECKPOINT.md, or "" (L-A00 8295388183).

    A feature branch that commits the lease table collides with the next status push
    (pull requests 401 and 404). In CI the head is compared with its merge base with `base`.
    Before a commit (`staged`) the index may also hold the block of HEAD, of a merge in
    progress or of `base`. An unreadable side is a problem, not a pass."""
    def run(*command: str) -> str:
        return subprocess.run(("git", *command), cwd=root, check=True, capture_output=True,
                              timeout=60, encoding="utf-8").stdout
    try:
        if staged:
            now, sides = run("show", ":CHECKPOINT.md"), ["HEAD", base]
            if (root / run("rev-parse", "--git-path", "MERGE_HEAD").strip()).exists():
                sides.append("MERGE_HEAD")
        else:
            now = run("show", "HEAD:CHECKPOINT.md")
            sides = [run("merge-base", base, "HEAD").strip()]
        if all(block_changed(run("show", f"{side}:CHECKPOINT.md"), now) for side in sides):
            return ("CHECKPOINT.md: the block tools/status.py writes was changed on this branch; "
                    "take it from next (only `status.py --push` writes it)")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        return f"CHECKPOINT.md: the generated block cannot be compared ({type(error).__name__})"
    return ""


def check_lease(root: Path, task: str = "") -> int:
    """For the working copy: 0 only if its task is leased now. Needs gh and the network."""
    def run(*command: str) -> str:
        return subprocess.run(command, cwd=root, check=True, capture_output=True, timeout=60,
                              encoding="utf-8").stdout
    held = ""
    try:
        branch = run("git", "rev-parse", "--abbrev-ref", "HEAD").strip()
        found = TASK_BRANCH.match(branch)
        block = block_problem(root, "origin/next", staged=True) if found else ""
        if block:
            print(block)
            return 1
        task = task or (f"T-{found[1]}" if found else "")
        if not TASK.fullmatch(task):
            print(f"lease: {branch} names no task (claude/tNN-…)")
            return 1
        repo = re.search(r"[/:]([\w.-]+/[\w.-]+?)(?:\.git)?/?$",
                         run("git", "remote", "get-url", "origin").strip())[1]
        comments = [c for page in (1, 2, 3) for c in json.loads(run(
            "gh", "api", f"repos/{repo}/issues/comments?sort=created&direction=desc"
                         f"&per_page=100&page={page}"))]
        locks = {line.split("refs/heads/")[-1] for line in run(
            "git", "ls-remote", "origin", f"refs/heads/claude/lock-{task}-g*").splitlines()}
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        problem, held = lease_problem(task, comments, locks, now)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        problem = f"cannot be confirmed ({type(error).__name__})"  # unknown is not a lease
    print(f"lease: {task} {problem or 'held; is this you? ' + held[:200]}")  # one account for all roles
    return 1 if problem else 0


def install_hook(root: Path) -> int:
    """A pre-commit hook for this clone and its worktrees. Another hook is never replaced."""
    path = Path(subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-path",
                                "hooks/pre-commit"], cwd=root, check=True, capture_output=True,
                               timeout=60, encoding="utf-8").stdout.strip())
    if path.exists() and path.read_text(encoding="utf-8") != HOOK:
        print(f"{path}: another hook is there")
        return 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(HOOK, encoding="utf-8")
    path.chmod(0o755)
    print(f"{path}: installed")
    return 0


def checks_of(path: Path) -> dict[str, str]:
    """Class.test -> the method without its docstring; empty if there is no such file."""
    found: dict[str, str] = {}
    if not path.is_file():
        return found
    for node in ast.parse(path.read_text("utf-8")).body:
        for item in node.body if isinstance(node, ast.ClassDef) else ():
            if isinstance(item, ast.FunctionDef) and item.name.startswith("test"):
                if ast.get_docstring(item) is not None:
                    item.body = item.body[1:]
                found[f"{node.name}.{item.name}"] = ast.dump(item)
    return found


def register(root: Path) -> tuple[list[tuple[str, str, bool, str, str]], set[str]]:
    """(entries (original file, check, replaced, replacement, heading), product files) of
    CHECKS*.md."""
    entries: list[tuple[str, str, bool, str, str]] = []
    products: set[str] = set()
    for doc in sorted((root / PENDING).glob("CHECKS*.md")):
        section, replaced, heading = "", False, ""
        for line in doc.read_text("utf-8").splitlines():
            if line.startswith("## "):
                section, replaced, heading = line[3:], False, ""
            elif line.startswith("### "):
                heading = line[4:]
                replaced = heading.startswith(REPLACED)
            elif line.startswith("產品檔："):
                products |= set(line[4:].split(", ")) - {"無"}
            elif section and line.startswith("- "):
                check, _, target = line[2:].partition(" → ")
                entries.append((section, check, replaced, target.strip("`"), heading))
    return entries, products


def check_frozen(root: Path) -> tuple[list[str], set[str]]:
    """Every file named in FREEZE.md is there, unchanged, with a reason."""
    table = root / PENDING / "FREEZE.md"
    if not table.is_file():
        return [f"{PENDING}/FREEZE.md: missing; {UNVERIFIED}"], set()
    errors: list[str] = []
    named: set[str] = set()
    for line in table.read_text("utf-8").splitlines():
        if not line.startswith("| ") or line.startswith("| 檔案 "):
            continue
        row = FREEZE_ROW.fullmatch(line)
        if not row or row[3].strip() in NOTHING:
            errors.append(f"FREEZE.md: a row needs file, SHA-256 and reason: {line[:80]}")
            continue
        name, path = row[1], root / row[1]
        if name in named:
            errors.append(f"FREEZE.md: {name} is listed twice")
        named.add(name)
        if not path.is_file():
            errors.append(f"{name}: frozen file is missing; its {UNVERIFIED}")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != row[2]:
            errors.append(f"{name}: frozen file changed; its {UNVERIFIED}")
    return errors, named


def kind(replaced: bool, target: str, heading: str) -> str:
    """The column of the README a register entry counts in; "" if its heading says none."""
    if replaced:
        same = not target or any(word in heading for word in AS_ORIGINAL)
        return KINDS[0] if same else KINDS[1]
    return KINDS[2] if heading.startswith(PARTIAL) else KINDS[3] if heading.startswith(NOT_RUN) else ""


def check_counts(root: Path, entries: list[tuple[str, str, bool, str, str]]) -> list[str]:
    """The numbers in the README of the register are those of its entries, file by file."""
    path = root / PENDING / "README.md"
    if not path.is_file():
        return [f"{PENDING}/README.md: missing"]
    text = path.read_text("utf-8")
    errors = [f"register: {name}: {check} stands under no known heading"
              for name, check, *rest in entries if not kind(*rest)]
    found: dict[str, dict[str, int]] = {}
    total = dict.fromkeys(KINDS, 0)
    for name, _, *rest in entries:
        column = kind(*rest)
        if column:
            found.setdefault(name, dict.fromkeys(KINDS, 0))[column] += 1
            total[column] += 1
    rows: dict[str, dict[str, int]] = {}
    for line in text.splitlines():
        row = FILE_ROW.fullmatch(line)
        if not row:
            continue
        if row[1] in rows:
            errors.append(f"{PENDING}/README.md: {row[1]} has two rows")
        rows[row[1]] = dict(zip(KINDS, map(int, (row[3], row[2] or 0, row[4], row[5]))))

    def shown(counts: dict[str, int] | None) -> str:
        return "、".join(f"{k} {n}" for k, n in counts.items()) if counts else "無此列"

    errors += [f"{PENDING}/README.md: per-file row of {name}: {shown(rows.get(name))}；"
               f"register: {shown(found.get(name))}"
               for name in sorted(set(rows) | set(found)) if rows.get(name) != found.get(name)]
    scopes = {row[1]: [int(n) for n in row.groups()[1:]]
              for row in map(SCOPE_ROW.fullmatch, text.splitlines()) if row}
    wanted = [sum(total.values()), *total.values()]
    parts = [numbers for name, numbers in scopes.items() if name != TOTAL]
    if (scopes.get(TOTAL) != wanted or [sum(column) for column in zip(*parts)] != wanted
            or any(numbers[0] != sum(numbers[1:]) for numbers in scopes.values())):
        errors.append(f"{PENDING}/README.md: the totals by scope do not add up to the register "
                      f"({shown(total)})")
    if UNRUN.findall(text) != [str(total[KINDS[2]] + total[KINDS[3]])]:
        errors.append(f"{PENDING}/README.md: 未驗（縮減版加未執行）合計 differs from the register")
    return errors


def check_pending(root: Path) -> list[str]:
    """D-089: originals kept and listed once, product files frozen, nothing runs them."""
    errors, named = check_frozen(root)
    folder = root / PENDING
    originals: dict[str, Path] = {}
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(root).as_posix()
        if path.parent == folder and path.name.startswith(ORIGINAL) and path.suffix == ".py":
            originals[path.name] = path
            if rel not in named:
                errors.append(f"{rel}: not listed in FREEZE.md")
        elif path.suffix != ".md":
            errors.append(f"{rel}: only {ORIGINAL}*.py and .md belong here")
    entries, products = register(root)
    errors += [f"{name}: named in the register but not in FREEZE.md"
               for name in sorted(products - named)]
    for name in sorted({entry[0] for entry in entries} - set(originals)):
        errors.append(f"register: {name} is not in {PENDING}")
    for name, path in originals.items():
        kept = checks_of(path)
        base = name.removeprefix(SECOND if name.startswith(SECOND) else ORIGINAL)
        if name.startswith(SECOND):
            first = checks_of(folder / (ORIGINAL + base))
            kept = {check: body for check, body in kept.items() if check not in first}
        listed = [entry for entry in entries if entry[0] == name]
        if sorted(entry[1] for entry in listed) != sorted(kept):
            errors.append(f"register: {name}: each preserved check must be listed exactly once")
        unit = checks_of(root / "tests" / "unit" / base)
        for _, check, replaced, target, heading in listed:
            if not replaced:
                continue
            file, _, other = target.partition("::")
            now = checks_of(root / "tests" / "unit" / file).get(other) if target else unit.get(check)
            same = not target or AS_ORIGINAL[0] in heading  # said to be the very same check
            if now is None or same and now != kept.get(check):
                errors.append(f"register: {name}: {check} is called replaced, but the "
                              "replacement is not in tests/unit or is not the same check")
    banned = re.compile(rf"{PENDING.rpartition('/')[2]}|{ORIGINAL}test_|{SECOND}test_|"
                        rf"(?m:^\s*(?:from|import)\s+{ORIGINAL})")
    for path in sorted((root / "tests" / "unit").rglob("*.py")):
        if banned.search(path.read_text("utf-8", "replace")):
            errors.append(f"tests/unit/{path.name}: refers to the pending originals (D-089)")
    return errors + check_counts(root, entries)


def pending_summary(root: Path) -> str:
    """What run_tests.py says after its result."""
    entries, _ = register(root)
    replaced = sum(entry[2] for entry in entries)
    return (f"D-089：原檢查 {len(entries)} 項，{replaced} 項原樣執行或有可執行替代，"
            f"{len(entries) - replaced} 項原版保存但未執行、未驗（發布阻擋）。"
            "上面的 OK 不表示這些防護已驗證。")


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    if sys.argv[1:2] == ["--lease"]:
        return check_lease(root, *sys.argv[2:3])
    if sys.argv[1:2] == ["--block"] and len(sys.argv) == 3:
        problem = block_problem(root, sys.argv[2])
        print(problem or "generated block: unchanged")
        return 1 if problem else 0
    if sys.argv[1:] == ["--install-hook"]:
        return install_hook(root)
    if sys.argv[1:] == ["--write"]:
        write_stats(root / "CHECKPOINT.md")
    files = tracked_files(root)
    errors = [e for f in files for e in check_file(root, f)]
    present = {f.relative_to(root).as_posix() for f in files}
    errors += [f"{name}: required file missing" for name in REQUIRED if name not in present]
    errors += check_settings(root)
    errors += check_pending(root)
    task_errors, stats = check_tasks((root / "CHECKPOINT.md").read_text(encoding="utf-8"))
    errors += task_errors
    errors += scan_messages(commit_log(root))
    total = sum(f.stat().st_size for f in files if f.is_file() and not f.is_symlink())
    if total > MAX_TOTAL_BYTES:
        errors.append(f"tracked files total {total} bytes exceeds {MAX_TOTAL_BYTES}")
    for error in errors:
        print(error.encode("utf-8", "backslashreplace").decode("utf-8"))
    print(stats)
    print(f"checked {len(files)} files, {len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

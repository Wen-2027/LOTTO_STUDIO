"""Repository gate: file allowlist, document limits, local links, secrets, session links/IDs.

Standard library only. Checks git-tracked files; exit code 1 on any violation.
It is a safety net, not a secret scanner: only commit messages are read from
history, and draw data pasted into an allowed text file is not detected.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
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
REQUIRED: tuple[str, ...] = (
    *LINE_LIMITS,
    ".gitignore",
    ".claude/settings.json",
    ".github/pull_request_template.md",
    ".github/workflows/ci.yml",
    "tools/check_repo.py",
)
# Allowlist: anything else needs a reviewed change here (CONSTITUTION 1, 5, 10).
ALLOWED_SUFFIXES: frozenset[str] = frozenset({".md", ".py", ".yml", ".yaml", ".toml"})
ALLOWED_FILES: frozenset[str] = frozenset(
    {".gitignore", ".claude/settings.json", "requirements.txt", "packages.txt", "uv.lock",
     "deploy/nas/backup_task.ps1"}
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
MAX_BYTES = 200_000
MAX_TOTAL_BYTES = 5_000_000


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
    limit = LINE_LIMITS.get(rel)
    lines = len(text.splitlines())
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


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    files = tracked_files(root)
    errors = [e for f in files for e in check_file(root, f)]
    present = {f.relative_to(root).as_posix() for f in files}
    errors += [f"{name}: required file missing" for name in REQUIRED if name not in present]
    errors += check_settings(root)
    errors += scan_messages(commit_log(root))
    total = sum(f.stat().st_size for f in files if f.is_file() and not f.is_symlink())
    if total > MAX_TOTAL_BYTES:
        errors.append(f"tracked files total {total} bytes exceeds {MAX_TOTAL_BYTES}")
    for error in errors:
        print(error.encode("utf-8", "backslashreplace").decode("utf-8"))
    print(f"checked {len(files)} files, {len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

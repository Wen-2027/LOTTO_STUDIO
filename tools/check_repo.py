"""Repository gate: document size limits, local links, forbidden files, secret patterns.

Standard library only. Checks git-tracked files; exit code 1 on any violation.
"""
from __future__ import annotations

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
    "CHECKPOINT.md": 60,
    "DECISION_LOG.md": 300,
}
# Draw data and user records must never be committed (CONSTITUTION 5 and 10).
FORBIDDEN_SUFFIXES: frozenset[str] = frozenset(
    {".csv", ".xlsx", ".xls", ".zip", ".db", ".sqlite", ".sqlite3", ".parquet", ".pem", ".key"}
)
FORBIDDEN_NAMES: frozenset[str] = frozenset({".env", "secrets.toml"})
SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{30,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{30,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)
LINK = re.compile(r"\]\(([^)\s]+)\)")
MAX_BYTES = 1_000_000


def tracked_files(root: Path) -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=root, check=True, capture_output=True, timeout=60
    ).stdout
    return [root / name for name in out.decode("utf-8").split("\0") if name]


def check_file(root: Path, path: Path) -> list[str]:
    rel = path.relative_to(root).as_posix()
    if path.name in FORBIDDEN_NAMES or path.suffix.lower() in FORBIDDEN_SUFFIXES:
        return [f"{rel}: forbidden file type"]
    if path.is_symlink() or not path.is_file():
        return [f"{rel}: not a regular file"]
    if path.stat().st_size > MAX_BYTES:
        return [f"{rel}: larger than {MAX_BYTES} bytes"]
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return [f"{rel}: not UTF-8 text"]

    errors = [f"{rel}: possible secret" for p in SECRET_PATTERNS if p.search(text)]
    limit = LINE_LIMITS.get(rel)
    lines = len(text.splitlines())
    if limit is not None and lines > limit:
        errors.append(f"{rel}: {lines} lines exceeds limit {limit}")
    if path.suffix == ".md":
        for target in LINK.findall(text):
            if "://" in target or target.startswith(("#", "mailto:")):
                continue
            local = target.split("#", 1)[0]
            if local and not (path.parent / local).exists():
                errors.append(f"{rel}: broken link {target}")
    return errors


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    files = tracked_files(root)
    errors = [e for f in files for e in check_file(root, f)]
    present = {f.relative_to(root).as_posix() for f in files}
    errors += [f"{name}: required document missing" for name in LINE_LIMITS if name not in present]
    for error in errors:
        print(error)
    print(f"checked {len(files)} files, {len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

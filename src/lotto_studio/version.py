"""Which code is running (T-238), without a subprocess or the network.

Standard library only, so it also runs alone on any checkout with nothing installed:

    python -I -B src/lotto_studio/version.py [checkout]

prints the line the health page shows for that tree.

commit: HEAD as the files under .git tell it (deploy/cloud/README.md).
Fingerprint: SHA-256 over TOP_FILES and every .py and .js file under src/lotto_studio, sorted
by path; for each the path, NUL, the length, NUL and the bytes, with CRLF read as LF (a
Windows checkout gives the same value). It describes the files on disk.
"""
from __future__ import annotations

import hashlib
import re
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOP_FILES = ("streamlit_app.py", "requirements.txt", ".streamlit/config.toml")
SOURCE_DIR = "src/lotto_studio"
SUFFIXES = (".py", ".js")
SHOWN = 12  # characters of either value on screen
_HASH = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def source_files(root: Path) -> list[tuple[str, Path]]:
    """(path as hashed, file), in the order hashed."""
    paths = [root / name for name in TOP_FILES]
    paths += [p for p in (root / SOURCE_DIR).rglob("*") if p.suffix in SUFFIXES]
    return sorted((p.relative_to(root).as_posix(), p) for p in paths if p.is_file())


@lru_cache(maxsize=4)
def _digest(root: Path, state: tuple) -> str:
    """``state`` only keys the cache: a changed file is hashed again, even while this module
    stays loaded. A read that fails raises and is not cached."""
    digest = hashlib.sha256()
    for name, *_ in state:
        data = (root / name).read_bytes().replace(b"\r\n", b"\n")
        digest.update(f"{name}\0{len(data)}\0".encode() + data)
    return digest.hexdigest()


def fingerprint(root: Path = ROOT) -> str:
    """"" if there are no source files or they cannot be read."""
    try:
        state = tuple((name, info.st_mtime_ns, info.st_size)
                      for name, path in source_files(root) for info in (path.stat(),))
        if not any(name.startswith(SOURCE_DIR) for name, *_ in state):
            return ""
        return _digest(root, state)
    except OSError:
        return ""


def _first_line(path: Path) -> str:
    return path.read_text("utf-8").split("\n", 1)[0].strip()


def commit(root: Path = ROOT) -> str:
    """The commit checked out at ``root``; "" if its .git files do not tell."""
    try:
        gitdir = root / ".git"
        if gitdir.is_file():  # a worktree or submodule: the file names the directory
            kind, _, where = _first_line(gitdir).partition(":")
            if kind != "gitdir" or not where.strip():
                return ""
            gitdir = root / where.strip()
        head = _first_line(gitdir / "HEAD")
        if _HASH.fullmatch(head):  # detached
            return head
        kind, _, ref = head.partition(" ")
        if kind != "ref:" or not ref.startswith("refs/") or ".." in ref:
            return ""
        shared = gitdir / "commondir"  # a worktree keeps branches with the main checkout
        common = gitdir / _first_line(shared) if shared.is_file() else gitdir
        if (common / ref).is_file():
            value = _first_line(common / ref)
            return value if _HASH.fullmatch(value) else ""
        for line in (common / "packed-refs").read_text("utf-8").splitlines():
            value, _, name = line.partition(" ")
            if name == ref and _HASH.fullmatch(value):
                return value
    except (OSError, ValueError):  # missing, unreadable, not text or not a usable path
        pass
    return ""


def line(root: Path = ROOT) -> str:
    """What the health page shows."""
    return (f"程式版本：commit {commit(root)[:SHOWN] or '讀不到'}｜"
            f"程式指紋 {fingerprint(root)[:SHOWN] or '算不出'}")


if __name__ == "__main__":
    target = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT
    print(line(target))
    raise SystemExit(0 if fingerprint(target) else 1)

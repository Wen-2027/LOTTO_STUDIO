"""Local storage under data/ (git-ignored): raw snapshots, manifest, canonical CSV."""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_DAILY = 512 * 1024  # bytes of a daily/ file (daily.py) that are read or sent
# Sources whose one address shows another draw each day: a later page replaces no earlier one.
PER_DATE_SOURCES = frozenset({"ctbc:result-page"})  # daily.SOURCE_ID


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_atomic(path: Path, content: bytes) -> None:
    """Write through a temporary file so a crash never leaves a partial file.

    The bytes reach the disk before the rename, so a power cut cannot leave the new name
    over an empty or short file. The directory is not synced: a lost rename keeps the old state.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(content)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


class _Bytes(bytes):
    """Content held by a ReadView; what was parsed from it stays with it."""

    made: dict[object, Any]


class _Text(str):
    made: dict[object, Any]


def parsed(content: Any, parse: Callable[[Any], Any]) -> Any:
    """``parse(content)``, as a copy of one result for content that a ReadView holds."""
    made = getattr(content, "made", None)
    if made is None:
        return parse(content)
    if parse not in made:
        made[parse] = parse(content)
    return made[parse].copy()


def _kept(content):  # type: ignore[no-untyped-def]
    content.made = {}
    return content


class ReadView:
    """A data directory for one command that only reads: each file is read once, so every
    caller sees the same bytes, or the same OSError. It offers only the reading calls of a
    Path that such a command makes, and is dropped with the command (no shared cache).
    It takes no lock: files written meanwhile may still be of different moments."""

    def __init__(self, path: Path, seen: dict[object, Any] | None = None) -> None:
        self._path, self._seen = path, {} if seen is None else seen

    def __truediv__(self, name: str) -> ReadView:
        return ReadView(self._path / name, self._seen)

    def _once(self, what: object, read: Callable[[], Any]) -> Any:
        key = (self._path, what)
        if key not in self._seen:
            try:
                self._seen[key] = read(), None
            except OSError as exc:
                self._seen[key] = None, exc
        value, error = self._seen[key]
        if error is not None:
            raise error
        return value

    def read_bytes(self) -> bytes:
        return self._once("bytes", lambda: _kept(_Bytes(self._path.read_bytes())))

    def read_text(self, encoding: str, errors: str = "strict") -> str:
        content = self.read_bytes()
        return self._once((encoding, errors), lambda: _kept(_Text(  # newlines as Path does
            io.TextIOWrapper(io.BytesIO(content), encoding=encoding, errors=errors).read())))

    def _there(self, ask: Callable[[], bool]) -> bool:
        try:  # by the read itself: a file is not "missing" here and read later
            self.read_bytes()
        except FileNotFoundError:
            return False
        except OSError:  # a folder, or no permission: ask as a Path would
            return self._once(ask.__name__, ask)
        return True

    def is_file(self) -> bool:
        return self._there(self._path.is_file)

    def exists(self) -> bool:
        return self._there(self._path.exists)

    @contextmanager
    def open(self, mode: str) -> Iterator[_Head]:
        if mode != "rb":
            raise ValueError("a ReadView only reads bytes")
        yield _Head(self)


class _Head:
    """The bounded read of an opened file (daily.read): no more is read than asked for."""

    def __init__(self, view: ReadView) -> None:
        self._view = view

    def read(self, size: int) -> bytes:
        def head() -> _Bytes:
            with self._view._path.open("rb") as handle:
                return _kept(_Bytes(handle.read(size)))

        return self._view._once(("head", size), head)


def read_manifest(root: Path) -> list[dict[str, Any]]:
    """The records of manifest.jsonl. A line that cannot be read (a write cut off) is
    reported by its number and left out; ``save_raw`` starts the next one on a new line."""
    try:
        content = (root / "manifest.jsonl").read_bytes()
    except FileNotFoundError:
        return []
    entries = []
    # Bytes, line by line: the cut may fall inside a character of one line.
    for number, line in enumerate(content.split(b"\n"), 1):
        if not line.strip():
            continue
        try:
            entries.append(json.loads(line.decode("utf-8")))
        except ValueError:
            logging.getLogger(__name__).warning(
                "manifest.jsonl 第 %d 行無法讀取，已略過", number)
    return entries


def unfinished_line(path: Path) -> bool:
    """True if the last write to this file stopped before its end of line."""
    if not path.exists() or not path.stat().st_size:
        return False
    with path.open("rb") as stored:
        stored.seek(-1, os.SEEK_END)
        return stored.read(1) != b"\n"


def intact(path: Path, digest: str) -> bool:
    """True if the copy at ``path`` can be read and holds the bytes it is named after."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() == digest
    except OSError:
        return False


def superseded(root: Path) -> set[str]:
    """Hashes whose every recorded origin was stored again later, with other bytes, and that
    later copy is intact. Such a copy, if damaged, no fetch of its origin would repair.

    A page of ``PER_DATE_SOURCES`` is never replaced: it alone shows that day's draw.
    An origin counts as the same whether downloaded or handed over by the Owner; a member of
    an archive (``<sha256>!<name>``) is the same member of a later archive of the same origin.
    """
    entries = [(str(e["source_id"]).removesuffix(":owner_supplied"),
                str(e["origin"]).removeprefix("owner_supplied:"), e["sha256"])
               for e in read_manifest(root)]
    fetched: dict[str, set[str]] = {}
    for _, origin, digest in entries:
        if "!" not in origin:
            fetched.setdefault(digest, set()).add(origin)
    latest: dict[tuple[str, str], str] = {}
    held: dict[str, set[tuple[str, str]]] = {}
    for source, origin, digest in entries:
        archive, gap, name = origin.partition("!")
        names = ([f"{url}!{name}" for url in fetched[archive]]
                 if gap and archive in fetched else [origin])
        for key in ((source, n) for n in names):
            latest[key] = digest
            held.setdefault(digest, set()).add(key)
    return {digest for digest, keys in held.items()
            if all(k[0] not in PER_DATE_SOURCES and latest[k] != digest
                   and intact(root / "raw" / f"{latest[k]}.bin", latest[k]) for k in keys)}


def recorded(root: Path, content: bytes, source_id: str, origin: str) -> bool:
    """True if these bytes are stored undamaged and the manifest already has this origin."""
    digest = hashlib.sha256(content).hexdigest()
    if not intact(root / "raw" / f"{digest}.bin", digest):
        return False
    return any((e["sha256"], e["source_id"], e["origin"]) == (digest, source_id, origin)
               for e in read_manifest(root))


def save_raw(root: Path, content: bytes, source_id: str, origin: str,
             **details: object) -> Path:
    """Keep the untouched source bytes, named by hash, and append to the manifest.

    A stored copy that no longer matches its name is written again from these bytes."""
    from .quality import RIGHTS_NOTE, SOURCES  # needs pandas; the lock and snapshots do not

    digest = hashlib.sha256(content).hexdigest()
    path = root / "raw" / f"{digest}.bin"
    if not intact(path, digest):
        write_atomic(path, content)
    entry = {"sha256": digest, "bytes": len(content), "source_id": source_id,
             "origin": origin, "retrieved_at": now_utc(), **details}
    source = SOURCES.get(source_id)
    if source is not None and not source.rights_fully_verified:
        entry.update(rights_fully_verified=False, rights_note=RIGHTS_NOTE)
    log = root / "manifest.jsonl"
    start = "\n" if unfinished_line(log) else ""
    with log.open("a", encoding="utf-8") as manifest:
        manifest.write(start + json.dumps(entry, ensure_ascii=False) + "\n")
    return path

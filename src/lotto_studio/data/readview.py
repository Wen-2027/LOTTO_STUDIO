"""A data directory read once per file, for one command that only reads (T-253).

It imports nothing of this package: draws.py and daily.py ask ``parsed`` for one parse
per content, and no import cycle comes of it.
"""
from __future__ import annotations

import io
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any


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

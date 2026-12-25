"""Open the stored bundle against a ``not_before`` floor (T-81).

The floor is the newest ``created_at`` accepted so far. FloorFile keeps it in a file,
which must exist already (its owner writes a first UTC time into it): a missing or
unreadable floor refuses, so deleting it cannot silently allow an old bundle.
MemoryFloor is for a deployment whose disk does not last (D-063): a fixed minimum
time from its settings, raised in the process only. Nothing else is written here;
the decrypted members stay in memory.
"""
from __future__ import annotations

import threading
from pathlib import Path

from .blobstore import BlobStore
from .bundle import Bundle, BundleError, parse_key, parse_time, unpack
from .store import write_atomic

_FLOOR_LOCK = threading.Lock()  # Streamlit sessions are threads of one process
# No real bundle is older. An earlier minimum is a mistake, such as the year 0115 of
# Windows' ROC calendar, that would let every old bundle in.
EARLIEST_MINIMUM = "2026-12-01T00:00:00Z"


class NoFloor(BundleError):
    """The floor cannot be read or saved."""


class NoBundle(BundleError):
    """The store holds no bundle."""


class BadMinTime(NoFloor):
    """The fixed minimum time is missing or badly formed."""


class FloorFile:
    """One line, YYYY-MM-DDTHH:MM:SSZ. Keep it outside the bundle's store."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def read(self) -> str:
        try:
            text = self.path.read_text("ascii").strip()
            parse_time(text, "not_before")
        except (OSError, ValueError):
            raise NoFloor("no usable not_before floor") from None
        return text

    def advance(self, created_at: str) -> None:
        """Only ever forward; the fixed-width format orders as text."""
        with _FLOOR_LOCK:  # read and write together, or an older time can land last
            if created_at > self.read():
                try:
                    write_atomic(self.path, f"{created_at}\n".encode("ascii"))
                except OSError:
                    raise NoFloor("the not_before floor cannot be saved") from None


class MemoryFloor:
    """The later of a fixed minimum time and the newest bundle this process accepted.
    A restart forgets the latter: only the minimum then keeps an old bundle out."""

    newest = ""  # one for all sessions of the process; only moves forward

    def __init__(self, minimum: str) -> None:
        try:
            parse_time(minimum, "not_before")
        except ValueError:
            raise BadMinTime("no usable minimum time") from None
        if minimum < EARLIEST_MINIMUM:
            raise BadMinTime("the minimum time is before any bundle could exist")
        self.minimum = minimum

    def read(self) -> str:
        with _FLOOR_LOCK:
            return max(self.minimum, MemoryFloor.newest)

    def advance(self, created_at: str) -> None:
        with _FLOOR_LOCK:
            MemoryFloor.newest = max(MemoryFloor.newest, created_at)


def open_bundle(store: BlobStore, key_text: str, floor: FloorFile | MemoryFloor,
                now: str | None = None) -> Bundle:
    """An accepted bundle, its time already saved as the floor, or BundleError."""
    key = parse_key(key_text)
    not_before = floor.read()
    blob = store.get()
    if blob is None:
        raise NoBundle("there is no bundle")
    opened = unpack(blob, key, not_before, now)
    floor.advance(opened.created_at)
    return opened

"""Open the stored bundle against a persisted ``not_before`` floor (T-81).

The floor is the newest ``created_at`` accepted so far. It must exist already (its
owner writes a first UTC time into it): a missing or unreadable floor refuses, so
deleting it cannot silently allow an old bundle. Nothing else is written here;
the decrypted members stay in memory.
"""
from __future__ import annotations

import threading
from pathlib import Path

from .blobstore import BlobStore
from .bundle import Bundle, BundleError, parse_key, parse_time, unpack
from .store import write_atomic

_FLOOR_LOCK = threading.Lock()  # Streamlit sessions are threads of one process


class NoFloor(BundleError):
    """The floor cannot be read or saved."""


class NoBundle(BundleError):
    """The store holds no bundle."""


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


def open_bundle(store: BlobStore, key_text: str, floor: FloorFile,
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

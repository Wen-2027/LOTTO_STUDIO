"""Where one encrypted bundle is kept (T-75): the base class and a local directory.
Nothing here opens a connection; githubstore.py holds the remote stores (D-063)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from .bundle import MAX_BUNDLE, BundleError
from .publish import ClearedBundle, cleared_bytes
from .store import write_atomic

BUNDLE_NAME = "draws.lsbundle"


class BlobStore(ABC):
    """get() and put() belong to this class; a store implements _read and _write only,
    so no store can skip the transfer check or the size limit."""

    def __init_subclass__(cls, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        if cls.get is not BlobStore.get or cls.put is not BlobStore.put:
            raise TypeError("a store implements _read and _write, not get or put")

    def get(self) -> bytes | None:
        """The stored bundle, or None when there is none."""
        blob = self._read(MAX_BUNDLE + 1)
        if blob is not None and len(blob) > MAX_BUNDLE:
            raise BundleError("bundle too large")
        return blob

    def put(self, cleared: ClearedBundle) -> None:
        """Replace it as a whole; anything publish() did not produce is refused."""
        blob = cleared_bytes(cleared)
        if len(blob) > MAX_BUNDLE:
            raise BundleError("bundle too large")
        self._write(blob)

    @abstractmethod
    def _read(self, limit: int) -> bytes | None:
        """At most ``limit`` bytes of the stored bundle, or None."""

    @abstractmethod
    def _write(self, blob: bytes) -> None:
        """Replace it as a whole; a reader never sees half of a bundle. Call put()."""


class DirectoryStore(BlobStore):
    def __init__(self, directory: Path) -> None:
        self.path = Path(directory) / BUNDLE_NAME

    def _read(self, limit: int) -> bytes | None:
        try:
            with self.path.open("rb") as handle:
                return handle.read(limit)
        except FileNotFoundError:
            return None

    def _write(self, blob: bytes) -> None:
        write_atomic(self.path, blob)

"""Where one encrypted bundle is kept (T-75). No storage provider has been chosen,
so only a local directory is implemented; nothing here opens a connection."""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from .bundle import MAX_BUNDLE, BundleError
from .publish import ClearedBundle, cleared_bytes
from .store import write_atomic

BUNDLE_NAME = "draws.lsbundle"


class BlobStore(Protocol):
    def get(self) -> bytes | None:
        """The stored bundle, or None when there is none."""

    def put(self, cleared: ClearedBundle) -> None:
        """Replace it as a whole; a reader never sees half of a bundle.

        The bytes to write come from publish.cleared_bytes(cleared) only, which
        refuses anything publish() did not produce.
        """


class DirectoryStore:
    def __init__(self, directory: Path) -> None:
        self.path = Path(directory) / BUNDLE_NAME

    def get(self) -> bytes | None:
        try:
            with self.path.open("rb") as handle:
                blob = handle.read(MAX_BUNDLE + 1)
        except FileNotFoundError:
            return None
        if len(blob) > MAX_BUNDLE:
            raise BundleError("bundle too large")
        return blob

    def put(self, cleared: ClearedBundle) -> None:
        blob = cleared_bytes(cleared)
        if len(blob) > MAX_BUNDLE:
            raise BundleError("bundle too large")
        write_atomic(self.path, blob)

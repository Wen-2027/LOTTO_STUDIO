"""Send the observation files to a remote store. DENIED by default (T-75, D-052).

A row may leave this machine only if its source id is in CLOUD_TRANSFER_ALLOWED.
That is a right of its own: permission to download or analyse (quality.SOURCES)
does not imply it. The list is empty, so every source is refused; adding an id
needs a ruling that confirms the right. Test data is no exception.
"""
from __future__ import annotations

from pathlib import Path

from .blobstore import BlobStore
from .bundle import MAX_MEMBER, MEMBERS, BundleError, pack, parse_key
from .draws import load_canonical

CLOUD_TRANSFER_ALLOWED: frozenset[str] = frozenset()


class TransferDenied(RuntimeError):
    """Nothing was sent."""


def _checked(data_dir: Path, name: str) -> bytes:
    """The bytes of one observation file, only if every row of it may be sent."""
    with (data_dir / name).open("rb") as handle:
        content = handle.read(MAX_MEMBER + 1)
    if len(content) > MAX_MEMBER:
        raise BundleError(f"{name} is too large")
    frame = load_canonical(content)
    if frame.empty:
        raise TransferDenied(f"{name} has no rows, so no right to send it can be shown")
    refused = sorted(set(frame["source_id"].fillna("")) - CLOUD_TRANSFER_ALLOWED)
    if refused:
        raise TransferDenied(f"{name}: cloud transfer not confirmed for source(s) {refused}")
    return content


def publish(data_dir: Path, store: BlobStore, key_text: str, code_sha: str) -> dict[str, int]:
    """Check every row of both files, then encrypt exactly the checked bytes and store."""
    members = {name: _checked(data_dir, name) for name in MEMBERS}
    blob = pack(members, code_sha, parse_key(key_text))
    store.put(blob)
    return {"bytes": len(blob), "members": len(members)}

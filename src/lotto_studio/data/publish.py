"""Send the observation files to a remote store. DENIED by default (T-75, D-052).

A row may leave this machine only if its source id is in CLOUD_TRANSFER_ALLOWED.
That is a right of its own: permission to download or analyse (quality.SOURCES)
does not imply it. The list is empty, so every source is refused; adding an id
needs a ruling that confirms the right. Test data is no exception.

The check holds at the store: BlobStore.put accepts a ClearedBundle only, and
publish() is the one place that makes it. This stops mistakes, not code that
reaches into this module's private names on purpose.
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from .bundle import MAX_MEMBER, MEMBERS, BundleError, pack, parse_key
from .draws import load_canonical
from .provenance import INDEX_SOURCE, read_facts

if TYPE_CHECKING:  # blobstore imports this module
    from .blobstore import BlobStore

CLOUD_TRANSFER_ALLOWED: frozenset[str] = frozenset()


class TransferDenied(RuntimeError):
    """Nothing was sent."""


_SEAL = object()  # for publish() alone


class ClearedBundle:
    """An encrypted bundle whose every row passed the check in publish()."""

    __slots__ = ("_blob",)

    def __init__(self, blob: bytes, seal: object) -> None:
        if seal is not _SEAL:
            raise TransferDenied("only publish() can clear a bundle for a store")
        self._blob = blob


def cleared_bytes(item: object) -> bytes:
    """What a store may write; every BlobStore.put takes its bytes from here."""
    if type(item) is not ClearedBundle:  # exact type: a subclass could skip the seal
        raise TransferDenied("a store accepts only what publish() produced")
    return item._blob


def _checked(data_dir: Path, name: str) -> tuple[bytes, set[str]]:
    """(bytes, row source ids) of one file, only if every row of it may be sent."""
    with (data_dir / name).open("rb") as handle:
        content = handle.read(MAX_MEMBER + 1)
    if len(content) > MAX_MEMBER:
        raise BundleError(f"{name} is too large")
    frame = load_canonical(content)
    if frame.empty:
        raise TransferDenied(f"{name} has no rows, so no right to send it can be shown")
    used = set(frame["source_id"].fillna(""))
    refused = sorted(used - CLOUD_TRANSFER_ALLOWED)
    if refused:
        raise TransferDenied(f"{name}: cloud transfer not confirmed for source(s) {refused}")
    return content, used


def publish(data_dir: Path, store: BlobStore, key_text: str, code_sha: str) -> dict[str, int]:
    """Check every row of both files, then encrypt exactly the checked bytes and store.

    For attribution, the facts of manifest.jsonl (URL, SHA-256, time) go along for
    the sources of the rows sent and for the link list; other records stay here.
    """
    checked = {name: _checked(data_dir, name) for name in MEMBERS}
    members = {name: content for name, (content, _) in checked.items()}
    wanted = {INDEX_SOURCE}.union(*(used for _, used in checked.values()))
    facts, skipped = read_facts(data_dir)
    sources = tuple(fact for fact in facts if fact.source_id in wanted)
    blob = pack(members, code_sha, parse_key(key_text), sources=sources,
                sources_skipped=skipped)
    store.put(ClearedBundle(blob, _SEAL))
    return {"bytes": len(blob), "members": len(members)}

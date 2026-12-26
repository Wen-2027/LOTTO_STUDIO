"""Send the observation files, encrypted, to a remote store (T-75, D-052, D-068).

A row may leave this machine only if its source id is in CLOUD_TRANSFER_ALLOWED.
That is a right of its own: permission to download or analyse (quality.SOURCES)
does not imply it. Every other source is refused, test data included; adding an id
needs a ruling that confirms the right. Never sent: source files (ZIP, CSV, documents).

The check holds at the store: BlobStore.put accepts a ClearedBundle only, and
publish() is the one place that makes it. This stops mistakes, not code that
reaches into this module's private names on purpose.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
from typing import TYPE_CHECKING

from .bundle import MAX_MEMBER, MEMBERS, BundleError, pack, parse_key, verify_key
from .draws import load_canonical
from .provenance import INDEX_SOURCE, read_facts
from .runs import read_run, to_json
from .store import write_atomic

if TYPE_CHECKING:  # blobstore imports this module
    from .blobstore import BlobStore

# The Owner's conditional permission of 2026-12-25 (D-068): draw facts and source records
# of the official yearly files, encrypted, to the Owner's private repository only. It
# claims no right of a third party and does not allow publishing (quality.SOURCES).
CLOUD_TRANSFER_ALLOWED: frozenset[str] = frozenset({
    "tlc:72921-linked-zip", "tlc:72921-linked-zip:owner_supplied"})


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


def _last_sent(state: Path) -> object:
    """The mark of the last successful call; None if the file holds nothing usable."""
    try:
        return json.loads(state.read_text("utf-8")).get("sent")
    except (OSError, ValueError, RecursionError, AttributeError):
        return None


def publish(data_dir: Path, store: BlobStore, key_text: str, code_sha: str,
            state: Path | None = None, target: str = "") -> dict[str, int | str]:
    """Check every row of both files, then encrypt exactly the checked bytes and store.

    For attribution, the facts of manifest.jsonl (URL, SHA-256, time) go along for
    the sources of the rows sent and for the link list; other records stay here. The
    outcome of the last update (runs.py) goes along too, also when it failed: the app
    then shows the last good rows together with that failure.

    With a ``state`` file, nothing is sent if the rows, last update, key, code and
    ``target`` are those of the last successful call. Encryption is random, so the plaintext files
    are compared, by a keyed hash.

    The result names the public key for the app's LOTTO_STUDIO_BUNDLE_VERIFY_KEY.
    """
    checked = {name: _checked(data_dir, name) for name in MEMBERS}
    members = {name: content for name, (content, _) in checked.items()}
    key = parse_key(key_text)
    public = {"verify_key": verify_key(key)}
    run = read_run(data_dir)
    mark = hmac.new(key, json.dumps([code_sha, target, to_json(run), *(
        hashlib.sha256(members[n]).hexdigest() for n in MEMBERS)]).encode(), "sha256").hexdigest()
    if state is not None and _last_sent(state) == mark:
        return {"unchanged": 1} | public
    wanted = {INDEX_SOURCE}.union(*(used for _, used in checked.values()))
    facts, skipped = read_facts(data_dir)
    sources = tuple(fact for fact in facts if fact.source_id in wanted)
    blob = pack(members, code_sha, key, sources=sources, sources_skipped=skipped, run=run)
    store.put(ClearedBundle(blob, _SEAL))
    if state is not None:
        write_atomic(state, json.dumps({"ok": True, "sent": mark}).encode())
    return {"bytes": len(blob), "members": len(members)} | public

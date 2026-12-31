"""Send the draw files, encrypted, to a remote store (T-75, D-052, D-068).

A row may leave this machine only if its source id is allowed for that file:
CLOUD_TRANSFER_ALLOWED for the observations, DAILY_TRANSFER_ALLOWED for the rows of the
daily result page. A refused row in the observations stops the whole transfer; a daily
file that fails any check is only left out, and the bundle says why.
That is a right of its own: permission to download or analyse (quality.SOURCES)
does not imply it. Every other source is refused, test data included; adding an id
needs a ruling that confirms the right. Never sent: source files (ZIP, CSV, documents).

The check holds at the store: BlobStore.put accepts a ClearedBundle only, and
publish() is the one place that makes it. This stops mistakes, not code that
reaches into this module's private names on purpose.

With a ``deploy`` store the same checked rows also go, signed but not encrypted, to the
private repository the app is deployed from (D-097), so that the app needs no key.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
from typing import Protocol

from .bundle import (
    DAILY, MAX_MEMBER, MEMBERS, BundleError, deploy_file, pack, parse_key, verify_key)
from .daily import NAMES, check_rows, enabled
from .draws import load_canonical
from .provenance import INDEX_SOURCE, read_facts
from .runs import read_run, to_json
from .store import MAX_DAILY, write_atomic

# The Owner's conditional permission of 2026-12-25 (D-068): draw facts and source records
# of the official yearly files, encrypted, to the Owner's private repository only. It
# claims no right of a third party and does not allow publishing (quality.SOURCES).
CLOUD_TRANSFER_ALLOWED: frozenset[str] = frozenset({
    "tlc:72921-linked-zip", "tlc:72921-linked-zip:owner_supplied"})

# Draw facts of the issuer's daily result page (T-31), under the same limits. L-A07:
# https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8084552090
DAILY_TRANSFER_ALLOWED: frozenset[str] = frozenset({"ctbc:result-page"})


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


class Store(Protocol):
    """What publish() asks of a destination. blobstore.BlobStore, which imports this
    module, is what meets it: its put() holds the check and the size limit."""

    def put(self, cleared: ClearedBundle) -> None:
        """Replace the stored bundle as a whole."""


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


def _checked_daily(data_dir: Path) -> tuple[dict[str, bytes], dict[str, str]]:
    """(daily files that may be sent, why the others are left out). Never raises: the
    observations do not wait for these. No file, no row, or a source that is switched off
    is no reason."""
    members: dict[str, bytes] = {}
    skipped: dict[str, str] = {}
    for game, name in zip(NAMES, DAILY) if enabled() else ():
        try:
            with (data_dir / name).open("rb") as handle:
                content = handle.read(MAX_DAILY + 1)
        except FileNotFoundError:
            continue
        except OSError:
            skipped[name] = "unreadable"
            continue
        rows, why = check_rows(content, game)
        if rows is None:
            skipped[name] = why
        elif not set(rows["source_id"]) <= DAILY_TRANSFER_ALLOWED:
            skipped[name] = "source"
        elif len(rows):
            members[name] = content
    return members, skipped


def _last_sent(state: Path) -> object:
    """The mark of the last successful call; None if the file holds nothing usable."""
    try:
        return json.loads(state.read_text("utf-8")).get("sent")
    except (OSError, ValueError, RecursionError, AttributeError):
        return None


def publish(data_dir: Path, store: Store, key_text: str, code_sha: str,
            state: Path | None = None, target: str = "",
            deploy: Store | None = None) -> dict[str, object]:
    """Check every row of each file, then encrypt exactly the checked bytes and store.

    For attribution, the facts of manifest.jsonl (URL, SHA-256, time) go along for
    the sources of the rows sent and for the link list; other records stay here. The
    outcome of the last update (runs.py) goes along too, also when it failed: the app
    then shows the last good rows together with that failure.

    ``deploy`` is written after ``store``; the mark is kept only when both were written,
    so a failed one is sent again. ``target`` names every destination.

    With a ``state`` file, nothing is sent if the rows, last update, key, code and
    ``target`` are those of the last successful call. Encryption is random, so the plaintext files
    are compared, by a keyed hash.

    The result names the daily files that were left out, with the reason, and the public
    key for the app's LOTTO_STUDIO_BUNDLE_VERIFY_KEY.
    """
    checked = {name: _checked(data_dir, name) for name in MEMBERS}
    daily, skipped_daily = _checked_daily(data_dir)
    members = {name: content for name, (content, _) in checked.items()} | daily
    key = parse_key(key_text)
    public = {"verify_key": verify_key(key)}
    run = read_run(data_dir)
    mark = hmac.new(key, json.dumps([code_sha, target, to_json(run), skipped_daily, *(
        [n, hashlib.sha256(members[n]).hexdigest()] for n in members)]).encode(),
        "sha256").hexdigest()
    if state is not None and _last_sent(state) == mark:
        return {"unchanged": 1} | public
    left_out = {"daily_skipped": skipped_daily} if skipped_daily else {}
    wanted = {INDEX_SOURCE}.union(*(used for _, used in checked.values()))
    facts, skipped = read_facts(data_dir)
    sources = tuple(fact for fact in facts if fact.source_id in wanted)
    blob = pack(members, code_sha, key, sources=sources, sources_skipped=skipped, run=run,
                daily_skipped=skipped_daily)
    store.put(ClearedBundle(blob, _SEAL))
    if deploy is not None:
        deploy.put(ClearedBundle(deploy_file(blob, key), _SEAL))
        left_out["deployed"] = 1
    if state is not None:
        write_atomic(state, json.dumps({"ok": True, "sent": mark}).encode())
    return {"bytes": len(blob), "members": len(members)} | left_out | public

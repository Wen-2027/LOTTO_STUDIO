"""Versioned snapshots of the data directory with a SHA-256 list (standard library).

``releases/<UTC stamp>/`` is never overwritten. Files that are only ever replaced
(raw, CSVs) are hard-linked to save space; logs, which are appended in place, and the
files set by hand (STATE) are copied. A snapshot is not a backup: copy it to other media. A file damaged in place is
damaged in every release that links it: such a release is left as it is and no longer
counts as the current one.
"""
from __future__ import annotations

import csv
import hashlib
import json
import logging
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .store import intact, superseded

TREES = ("raw", "observations", "canonical", "quarantine", "daily")
LOGS = ("manifest.jsonl", "update_log.jsonl", "daily_log.jsonl")
# The hand-entered draw dates (routine.py) and the stop of the daily page (daily.py; a test
# keeps the names equal). No fetch brings them back, and a change of one is new content.
STOP = "daily_stop.json"
STATE = ("schedule_exceptions.json", STOP)
SUMS_NAME = "SHA256SUMS"
META_NAME = "META.json"
# Same columns and order as the row hash written by the importer.
ROW_FIELDS = ("game", "period", "draw_date", "m1", "m2", "m3", "m4", "m5", "m6", "extra")


log = logging.getLogger(__name__)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _files(root: Path) -> list[str]:
    """Relative paths of all files except the sum list; links are refused."""
    found = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"symbolic link not allowed: {path}")
        rel = path.relative_to(root).as_posix()
        if path.is_file() and rel != SUMS_NAME and not path.name.startswith(".tmp-"):
            found.append(rel)
    return found


def read_sums(path: Path) -> dict[str, str]:
    sums: dict[str, str] = {}
    for line in path.read_text("utf-8").splitlines():
        digest, gap, rel = line.partition("  ")
        parts = rel.split("/")
        if not gap or len(digest) != 64 or rel.startswith("/") or ".." in parts or rel in sums:
            raise ValueError(f"bad line in {SUMS_NAME}: {line!r}")
        sums[rel] = digest
    return sums


def _content(sums: dict[str, str]) -> dict[str, str]:
    return {rel: digest for rel, digest in sums.items()
            if rel.split("/")[0] in TREES or rel in STATE}


def _place(source: Path, target: Path, link: bool) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if link:
        try:
            os.link(source, target)
            return
        except OSError:  # file system without hard links
            pass
    shutil.copyfile(source, target)


def _copy_state(source: Path, target: Path) -> None:
    """A stop holds by being there (daily.py), so one made with ``sudo touch`` that only
    root may read is kept as an empty file rather than ending the run."""
    try:
        _place(source, target, link=False)
    except PermissionError:
        if source.name != STOP:
            raise
        target.write_bytes(b"")
        log.warning("%s 讀不到內容，快照只記下停止標記本身（空檔）", source.name)


def _collect(data_dir: Path, work: Path) -> None:
    """Put the data, logs and hand-set files into ``work``; refused without raw files."""
    for tree in TREES:
        if (data_dir / tree).is_dir():
            for rel in _files(data_dir / tree):
                _place(data_dir / tree / rel, work / tree / rel, link=True)
    if not (work / "raw").is_dir():
        raise ValueError("nothing to snapshot: no raw files")
    for name in LOGS:
        if (data_dir / name).is_file():
            _place(data_dir / name, work / name, link=False)
    for name in STATE:
        if (data_dir / name).is_file():
            _copy_state(data_dir / name, work / name)


def _misnamed_raw(sums: dict[str, str]) -> list[str]:
    """Raw files whose bytes are no longer the ones their name stands for."""
    return [r for r, d in sums.items() if r.startswith("raw/") and r != f"raw/{d}.bin"]


def _leave_out_replaced(data_dir: Path, work: Path, sums: dict[str, str]) -> None:
    """Drop from ``work`` and ``sums`` the damaged raw files that were stored again;
    refused, with nothing dropped, while any other raw file is damaged."""
    damaged = _misnamed_raw(sums)
    if not damaged:
        return
    replaced = {f"raw/{digest}.bin" for digest in superseded(data_dir)}
    if blocking := [r for r in damaged if r not in replaced]:
        raise ValueError(f"raw files do not match their names: {blocking}")
    for rel in damaged:
        (work / rel).unlink()  # the link or copy in work only
        del sums[rel]
        log.warning("%s 已損壞；同一來源之後另存了完好的版本，本次快照不收它，檔案原地保留", rel)


def _unchanged(releases: Path, sums: dict[str, str]) -> dict[str, str] | None:
    """The latest release, if it lists this content and still holds what it lists."""
    older = sorted(p for p in releases.iterdir() if not p.name.startswith("."))
    if not older:
        return None
    listed = read_sums(older[-1] / SUMS_NAME)
    if _content(listed) != _content(sums):
        return None
    if broken := [r for r, d in listed.items() if not intact(older[-1] / r, d)]:
        log.warning("快照 %s 的檔案與清單不符，另建新快照，舊快照保留原狀：%s",
                    older[-1].name, broken[:10])
        return None
    return {"path": str(older[-1]), "state": "unchanged",
            "sums_sha256": sha256_file(older[-1] / SUMS_NAME)}


def _release(releases: Path, work: Path, sums: dict[str, str], code_ref: str) -> dict[str, str]:
    """Write META and the sum list into ``work`` and give it its name under ``releases``."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    meta = {"created_at": stamp, "code_ref": code_ref}
    (work / META_NAME).write_text(json.dumps(meta) + "\n", "utf-8")
    sums[META_NAME] = sha256_file(work / META_NAME)
    listing = "".join(f"{sums[rel]}  {rel}\n" for rel in sorted(sums))
    (work / SUMS_NAME).write_text(listing, "utf-8")
    # Not on Windows: read-only also marks the linked originals there, and a
    # read-only file cannot be replaced by the next import.
    if os.name != "nt":
        for path in work.rglob("*"):
            if path.is_file():
                path.chmod(0o444)
    target, number = releases / stamp, 0
    while target.exists():
        number += 1
        target = releases / f"{stamp}-{number:02d}"
    work.chmod(0o755)
    work.rename(target)
    return {"path": str(target), "state": "created",
            "sums_sha256": sha256_file(target / SUMS_NAME)}


def create(data_dir: Path, code_ref: str) -> dict[str, str]:
    """Snapshot the current data; nothing new is written if the data is unchanged and the
    latest release still holds the bytes it lists.

    A damaged raw file stops the run, unless a later copy of its origin replaced it
    (``store.superseded``): then it is left out of the release, and stays in raw/.
    The caller must hold the data lock.
    """
    releases = data_dir / "releases"
    releases.mkdir(parents=True, exist_ok=True)
    for leftover in releases.glob(".tmp-*"):  # from an interrupted run
        shutil.rmtree(leftover)
    work = Path(tempfile.mkdtemp(dir=releases, prefix=".tmp-"))
    try:
        _collect(data_dir, work)
        sums = {rel: sha256_file(work / rel) for rel in _files(work)}
        _leave_out_replaced(data_dir, work, sums)
        return _unchanged(releases, sums) or _release(releases, work, sums, code_ref)
    finally:
        if work.exists():
            shutil.rmtree(work)


def _bad_rows(path: Path) -> list[int]:
    with path.open(encoding="utf-8", newline="") as handle:
        rows = csv.DictReader(handle)
        missing = {*ROW_FIELDS, "content_sha256"} - set(rows.fieldnames or ())
        if missing:
            raise ValueError(f"missing columns {sorted(missing)}")
        return [number for number, row in enumerate(rows, 2)
                if hashlib.sha256((",".join(str(row[f]) for f in ROW_FIELDS) + "\n").encode()
                                  ).hexdigest() != row["content_sha256"]]


def verify(snapshot: Path, expect: str | None = None) -> list[str]:
    """Return every problem found; an empty list means the snapshot is intact.

    ``expect`` is the SHA-256 of the sum list noted elsewhere; without it, someone
    who can rewrite both files and list goes unnoticed.
    """
    try:
        sums = read_sums(snapshot / SUMS_NAME)
        present = set(_files(snapshot))
    except (OSError, ValueError) as exc:
        return [str(exc)]
    errors = []
    if expect and sha256_file(snapshot / SUMS_NAME) != expect.lower():
        errors.append(f"{SUMS_NAME} does not match the expected SHA-256")
    errors += [f"missing: {rel}" for rel in sorted(set(sums) - present)]
    errors += [f"not listed: {rel}" for rel in sorted(present - set(sums))]
    for rel in sorted(present & set(sums)):
        if sha256_file(snapshot / rel) != sums[rel]:
            errors.append(f"changed: {rel}")
        elif rel.startswith("raw/") and rel != f"raw/{sums[rel]}.bin":
            errors.append(f"raw name does not match content: {rel}")
        elif rel.endswith(".csv") and rel.split("/")[0] in TREES:
            try:
                bad = _bad_rows(snapshot / rel)
            except (ValueError, csv.Error) as exc:
                errors.append(f"{rel}: {exc}")
            else:
                if bad:
                    errors.append(f"{rel}: row hash mismatch at lines {bad[:10]}")
    return errors


def restore(snapshot: Path, destination: Path, expect: str | None = None) -> list[str]:
    """Copy a verified snapshot into a new or empty directory and verify the copy."""
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        raise ValueError(f"destination must be new or empty: {destination}")
    errors = verify(snapshot, expect)
    if errors:
        return errors
    for rel in [*read_sums(snapshot / SUMS_NAME), SUMS_NAME]:
        _place(snapshot / rel, destination / rel, link=False)
    return verify(destination, expect)

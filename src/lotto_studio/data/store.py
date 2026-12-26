"""Local storage under data/ (git-ignored): raw snapshots, manifest, canonical CSV."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

MAX_DAILY = 512 * 1024  # bytes of a daily/ file (daily.py) that are read or sent


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_atomic(path: Path, content: bytes) -> None:
    """Write through a temporary file so a crash never leaves a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(content)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def recorded(root: Path, content: bytes, source_id: str, origin: str) -> bool:
    """True if these bytes are stored and the manifest already has this origin."""
    digest = hashlib.sha256(content).hexdigest()
    manifest = root / "manifest.jsonl"
    if not (root / "raw" / f"{digest}.bin").exists() or not manifest.exists():
        return False
    entries = (json.loads(line) for line in manifest.read_text("utf-8").splitlines() if line)
    return any((e["sha256"], e["source_id"], e["origin"]) == (digest, source_id, origin)
               for e in entries)


def save_raw(root: Path, content: bytes, source_id: str, origin: str,
             **details: object) -> Path:
    """Keep the untouched source bytes, named by hash, and append to the manifest."""
    from .quality import RIGHTS_NOTE, SOURCES  # needs pandas; the lock and snapshots do not

    digest = hashlib.sha256(content).hexdigest()
    path = root / "raw" / f"{digest}.bin"
    if not path.exists():
        write_atomic(path, content)
    entry = {"sha256": digest, "bytes": len(content), "source_id": source_id,
             "origin": origin, "retrieved_at": now_utc(), **details}
    source = SOURCES.get(source_id)
    if source is not None and not source.rights_fully_verified:
        entry.update(rights_fully_verified=False, rights_note=RIGHTS_NOTE)
    with (root / "manifest.jsonl").open("a", encoding="utf-8") as manifest:
        manifest.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return path

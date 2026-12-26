"""What the last automatic update did, for the health page (T-57, T-81).

Taken from update_log.jsonl and the hand-entered schedule changes; the encrypted
bundle carries it so that the app can tell a failed update from a failed transfer.
publish.py adds whether the daily result page is stopped (daily.halted).
Times and status words only: no error text, address, path or draw data.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import routine

_UTC_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
WORDS = frozenset({  # what `data_cli.py update` logs, and a line that cannot be read
    "ok", "partial", "denied", "rate_limited", "wait_requested", "failed", "unreadable"})
HALTED = frozenset({"", "stopped", "unreadable"})  # what daily.halted() answers
UNKNOWN = "unknown"  # read from a bundle made before daily_halted; never written


@dataclass(frozen=True)
class RunState:
    attempt_at: str = ""  # UTC; "" if no update was ever logged
    attempt: str = ""     # one of WORDS
    download_at: str = ""  # UTC; the latest one whose files all arrived, stored or not
    success_at: str = ""  # UTC; the latest one that ended "ok": everything also passed
    changes: dict[str, routine.Exceptions] = field(
        default_factory=lambda: routine.parse_exceptions({}))
    daily_halted: str = ""  # one of HALTED, or UNKNOWN


def _entry(line: str) -> tuple[str, str]:
    try:
        entry = json.loads(line)
        at, status = entry["at"], entry["status"]
        if _UTC_TIME.fullmatch(at) and status in WORDS:
            return at, status
    except (ValueError, TypeError, KeyError, RecursionError):
        pass
    return "", "unreadable"


def read_run(data_dir: Path) -> RunState:
    """Never raises: this only describes the data, it must not keep them from being read."""
    try:
        changes = routine.load_exceptions(data_dir)
    except (OSError, ValueError):  # the update reports a bad hand entry itself
        changes = routine.parse_exceptions({})
    try:
        lines = (data_dir / "update_log.jsonl").read_text("utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        lines = []
    except OSError:
        return RunState(attempt="unreadable", changes=changes)
    if not lines:
        return RunState(changes=changes)
    at, status = _entry(lines[-1])
    ended = [_entry(line) for line in reversed(lines)]
    download = next((t for t, word in ended if word in ("ok", "partial")), "")
    success = next((t for t, word in ended if word == "ok"), "")
    return RunState(at, status, download, success, changes)


def to_json(run: RunState) -> dict[str, object]:
    halted = {} if run.daily_halted == UNKNOWN else {"daily_halted": run.daily_halted}
    return halted | {"attempt_at": run.attempt_at, "attempt": run.attempt,
            "download_at": run.download_at, "success_at": run.success_at,
            "changes": {game: {"added": sorted(d.isoformat() for d in change.added),
                               "cancelled": sorted(d.isoformat() for d in change.cancelled)}
                        for game, change in run.changes.items()}}


def from_json(data: object) -> RunState:
    """Strict: ValueError for anything to_json() would not have written. A record
    without daily_halted, as written before it existed, reads as UNKNOWN."""
    fields = {"attempt_at", "attempt", "download_at", "success_at", "changes"}
    if not isinstance(data, dict) or set(data) - {"daily_halted"} != fields:
        raise ValueError("unexpected run fields")
    halted = data.get("daily_halted", UNKNOWN)
    if "daily_halted" in data and not (isinstance(halted, str) and halted in HALTED):
        raise ValueError("unknown daily source state")
    word = data["attempt"]
    times = [data[name] for name in ("attempt_at", "download_at", "success_at")]
    if not all(isinstance(t, str) and (not t or _UTC_TIME.fullmatch(t)) for t in times):
        raise ValueError("run times must be UTC")
    if not isinstance(word, str) or word not in WORDS | {""}:
        raise ValueError("unknown run status")
    return RunState(times[0], word, *times[1:], routine.parse_exceptions(data["changes"]),
                    halted)

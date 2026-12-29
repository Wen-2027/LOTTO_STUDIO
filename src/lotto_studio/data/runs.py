"""What the last automatic update did, for the health page (T-57, T-81).

Taken from update_log.jsonl, the hand-entered schedule changes and whether the daily
page is halted; the encrypted bundle carries it so that the app can tell a failed update
from a failed transfer.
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
HALTED = frozenset({"stopped", "unreadable"})  # data.daily.halted
# What a logged update could not look up although it went on: the codes of `status`, from
# update.NEW_YEAR_PROBLEMS and its `index_problem`.
PROBLEMS = ("index_failed", "new_year_failed", "new_year_unlisted")
_FIELDS = frozenset({"attempt_at", "attempt", "download_at", "success_at", "changes"})


@dataclass(frozen=True)
class RunState:
    attempt_at: str = ""  # UTC; "" if no update was ever logged
    attempt: str = ""     # one of WORDS
    download_at: str = ""  # UTC; the latest one whose files all arrived, stored or not
    success_at: str = ""  # UTC; the latest one that ended "ok": everything also passed
    changes: dict[str, routine.Exceptions] = field(
        default_factory=lambda: routine.parse_exceptions({}))
    daily_halted: str = ""  # one of HALTED; "" if the daily page is read as usual
    problems: tuple[str, ...] = ()  # of the latest attempt, in the order of PROBLEMS


def _entry(line: str) -> tuple[str, str]:
    try:
        entry = json.loads(line)
        at, status = entry["at"], entry["status"]
        if _UTC_TIME.fullmatch(at) and status in WORDS:
            return at, status
    except (ValueError, TypeError, KeyError, RecursionError):
        pass
    return "", "unreadable"


def _problems(line: str) -> tuple[str, ...]:
    """Fixed codes only: nothing else of the logged detail is taken along."""
    try:
        detail = json.loads(line)["detail"]
        found = (f"index_{detail.get('index_problem')}",
                 f"new_year_{detail.get('new_year_problem')}")
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return ()
    return tuple(code for code in PROBLEMS if code in found)


def read_run(data_dir: Path) -> RunState:
    """Never raises: this only describes the data, it must not keep them from being read."""
    from .daily import halted  # not needed by the app side, which only parses

    halt = halted(data_dir)
    try:
        changes = routine.load_exceptions(data_dir)
    except (OSError, ValueError):  # the update reports a bad hand entry itself
        changes = routine.parse_exceptions({})
    try:
        lines = (data_dir / "update_log.jsonl").read_text("utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        lines = []
    except OSError:
        return RunState(attempt="unreadable", changes=changes, daily_halted=halt)
    if not lines:
        return RunState(changes=changes, daily_halted=halt)
    at, status = _entry(lines[-1])
    ended = [_entry(line) for line in reversed(lines)]
    download = next((t for t, word in ended if word in ("ok", "partial")), "")
    success = next((t for t, word in ended if word == "ok"), "")
    return RunState(at, status, download, success, changes, halt, _problems(lines[-1]))


def to_json(run: RunState) -> dict[str, object]:
    """``daily_halted`` and ``problems`` are written only when there is something to say:
    otherwise the form is the one that an app from before these fields reads."""
    out: dict[str, object] = {"attempt_at": run.attempt_at, "attempt": run.attempt,
            "download_at": run.download_at, "success_at": run.success_at,
            "changes": {game: {"added": sorted(d.isoformat() for d in change.added),
                               "cancelled": sorted(d.isoformat() for d in change.cancelled)}
                        for game, change in run.changes.items()}}
    if run.daily_halted:
        out["daily_halted"] = run.daily_halted
    if run.problems:
        out["problems"] = list(run.problems)
    return out


def from_json(data: object) -> RunState:
    """Strict: ValueError for anything to_json() would not have written."""
    if not isinstance(data, dict) or set(data) - {"daily_halted", "problems"} != _FIELDS:
        raise ValueError("unexpected run fields")
    halt = data.get("daily_halted", "")
    if "daily_halted" in data and not (isinstance(halt, str) and halt in HALTED):
        raise ValueError("unknown daily page state")
    found = data.get("problems", [])
    if "problems" in data and not (isinstance(found, list) and found
                                   and found == [code for code in PROBLEMS if code in found]):
        raise ValueError("unknown run problem")
    word = data["attempt"]
    times = [data[name] for name in ("attempt_at", "download_at", "success_at")]
    if not all(isinstance(t, str) and (not t or _UTC_TIME.fullmatch(t)) for t in times):
        raise ValueError("run times must be UTC")
    if not isinstance(word, str) or word not in WORDS | {""}:
        raise ValueError("unknown run status")
    return RunState(times[0], word, *times[1:], routine.parse_exceptions(data["changes"]), halt,
                    tuple(found))

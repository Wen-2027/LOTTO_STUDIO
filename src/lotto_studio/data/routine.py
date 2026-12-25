"""The Owner's fixed routine draw schedule (D-049).

Used for scheduling, overdue detection and retries ONLY. It is NOT official
verification: ``schedule.py``, G-DATA continuity (SPEC 8.2) and historical special
draws never read this module.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .schedule import DrawCalendar

DRAW_TIME = "20:30"  # Asia/Taipei
DELAY_HOURS = 4.0    # update at draw time + 4 h, that is 00:30 the next day
WEEKDAYS: Mapping[str, frozenset[int]] = {  # Monday = 0
    "L": frozenset({1, 4}),  # Tue, Fri -> updates Wed, Sat
    "P": frozenset({0, 3}),  # Mon, Thu -> updates Tue, Fri
}
EXCEPTIONS_FILE = "schedule_exceptions.json"


@dataclass(frozen=True)
class Exceptions:
    """Announced changes entered by hand: a postponement is one of each."""

    added: frozenset[date] = frozenset()
    cancelled: frozenset[date] = frozenset()


def load_exceptions(data_dir: Path) -> dict[str, Exceptions]:
    """``{"L": {"added": ["YYYY-MM-DD"], "cancelled": []}, "P": {...}}``; all optional."""
    path = data_dir / EXCEPTIONS_FILE
    if not path.exists():
        return parse_exceptions({})
    try:
        data = json.loads(path.read_text("utf-8-sig"))
    except ValueError as exc:
        raise ValueError(f"{EXCEPTIONS_FILE} is not valid: {exc}") from exc
    return parse_exceptions(data)


def parse_exceptions(data: object) -> dict[str, Exceptions]:
    """The content of the file; ValueError unless all of it is understood."""
    try:
        if set(data) - set(WEEKDAYS):
            raise ValueError("unknown game")
        out = {}
        for game in WEEKDAYS:
            entry = data.get(game, {})
            if set(entry) - {"added", "cancelled"}:
                raise ValueError("unknown key")
            added = frozenset(map(date.fromisoformat, entry.get("added", [])))
            cancelled = frozenset(map(date.fromisoformat, entry.get("cancelled", [])))
            if added & cancelled:
                raise ValueError("a date is both added and cancelled")
            out[game] = Exceptions(added, cancelled)
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError(f"{EXCEPTIONS_FILE} is not valid: {exc}") from exc
    return out


def expects_draw(game: str, calendar: DrawCalendar, day: date, changes: Exceptions) -> bool:
    """Hand-entered change, else the verified calendar, else the Owner's weekdays."""
    if day in changes.cancelled:
        return False
    if day in changes.added:
        return True
    official = calendar.is_draw_day(day)
    return day.weekday() in WEEKDAYS[game] if official is None else official

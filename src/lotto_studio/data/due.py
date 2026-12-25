"""Which draws should be here by now (SPEC 8.5). ``overdue`` is a pure function.

A draw day is due at draw time + delay, Asia/Taipei. Which days are expected comes
from the verified calendar first and the Owner's fixed schedule (routine.py, D-049)
where the calendar cannot judge. Such days stay marked as not officially verified.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from functools import partial
from pathlib import Path

from . import draws, routine
from .schedule import CALENDARS, DrawCalendar

TAIPEI = timezone(timedelta(hours=8))  # Taiwan has no daylight saving time
LOOKBACK_DAYS = 35  # recent misses between stored draws; older ones are GAP's job
FRESH = timedelta(hours=24)  # only these are worth a retry before the next daily run


@dataclass(frozen=True)
class Due:
    first_checked: date
    last_checked: date | None
    overdue: tuple[date, ...]     # expected, due, not stored
    unverified: tuple[date, ...]  # due days the calendar cannot judge
    fresh: bool                   # an overdue draw became due within the last day
    no_data: bool
    late: bool = False            # an overdue draw has been due for more than a day

    @property
    def status(self) -> list[str]:
        flags = {"NO_DATA": self.no_data, "STALE": bool(self.overdue),
                 "SCHEDULE_UNVERIFIED": bool(self.unverified)}
        return [name for name, on in flags.items() if on] or ["OK"]


def due_at(day: date, draw_time: str, delay_hours: float) -> datetime:
    match = re.fullmatch(r"([01][0-9]|2[0-3]):([0-5][0-9])", draw_time)
    if not match or not 0 <= delay_hours < 24:
        raise ValueError("need draw time HH:MM and 0 <= delay hours < 24")
    at = datetime.combine(day, time(int(match[1]), int(match[2])), TAIPEI)
    return at + timedelta(hours=delay_hours)


def overdue(
    calendar: DrawCalendar, stored: Iterable[date], now: datetime, draw_time: str,
    delay_hours: float, lookback_days: int = LOOKBACK_DAYS,
    expects: Callable[[date], bool] | None = None,
) -> Due:
    """Compare expected, already due days with the stored draw dates.

    Without ``expects`` only days the calendar itself schedules are expected.
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    have = set(stored)
    today = now.astimezone(TAIPEI).date()
    first = today - timedelta(days=lookback_days)
    if have:  # from the day after the newest row however old; never before the data
        first = max(min(first, max(have) + timedelta(days=1)), min(have))
    days = [first + timedelta(n) for n in range((today - first).days + 1)]
    days = [d for d in days if due_at(d, draw_time, delay_hours) <= now]
    judged = [(d, calendar.is_draw_day(d)) for d in days]
    missing = tuple(d for d, scheduled in judged
                    if d not in have and (expects(d) if expects else scheduled))
    recent = [due_at(d, draw_time, delay_hours) > now - FRESH for d in missing]
    return Due(
        first_checked=first, last_checked=days[-1] if days else None, overdue=missing,
        unverified=tuple(d for d, scheduled in judged if scheduled is None and d not in have),
        fresh=any(recent), no_data=not have, late=not all(recent))


def stored_dates(data_dir: Path, game: str) -> list[date]:
    """Draw dates in the canonical file (quarantined periods are not in it)."""
    path = data_dir / "canonical" / f"draws_{game}.csv"
    if not path.is_file():
        return []
    return [date.fromisoformat(d) for d in draws.load_canonical(path.read_bytes())["draw_date"]]


def report(
    data_dir: Path, now: datetime, draw_time: str, delay_hours: float
) -> dict[str, dict[str, object]]:
    """Dates and flags only, for both games."""
    out: dict[str, dict[str, object]] = {}
    changes = routine.load_exceptions(data_dir)
    for game, calendar in CALENDARS.items():
        due = overdue(calendar, stored_dates(data_dir, game), now, draw_time, delay_hours,
                      expects=partial(routine.expects_draw, game, calendar,
                                      changes=changes[game]))
        out[game] = {
            "status": due.status, "calendar_version": calendar.version,
            "checked": [due.first_checked.isoformat(),
                        due.last_checked and due.last_checked.isoformat()],
            "overdue": [d.isoformat() for d in due.overdue],
            # expected by the Owner's setting or a hand entry, not by the official calendar
            "overdue_by_owner_setting": [
                d.isoformat() for d in due.overdue if not calendar.is_draw_day(d)],
            "unverified_days": len(due.unverified), "retry_useful": due.fresh,
            "late": due.late,
        }
    return out

"""Which draws should be here by now (SPEC 8.5). ``overdue`` is a pure function.

A draw day is due at draw time + delay, Asia/Taipei. Which days are expected comes
from the verified calendar first and the Owner's fixed schedule (routine.py, D-049)
where the calendar cannot judge. Such days stay marked as not officially verified.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from functools import partial
from pathlib import Path

from . import draws, quality, routine
from .schedule import CALENDARS, DrawCalendar

TAIPEI = timezone(timedelta(hours=8))  # Taiwan has no daylight saving time
LOOKBACK_DAYS = 35  # recent misses between stored draws; older ones are GAP's job
# ... except at the end of an earlier year, which period numbers cannot show: check()
FRESH = timedelta(hours=24)  # only these are worth a retry before the next daily run
REPORT_GRACE = timedelta(hours=2)  # for a run and its transfer to finish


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
    expects: Callable[[date], bool] | None = None, waiting: Iterable[date] = (),
) -> Due:
    """Compare expected, already due days with the stored draw dates.

    Without ``expects`` only days the calendar itself schedules are expected. ``waiting``
    dates are not missing either, but do not count as stored: a gap before them stays.
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    have, held = set(stored), set(waiting)
    held |= have
    today = now.astimezone(TAIPEI).date()
    first = today - timedelta(days=lookback_days)
    if have:  # from the day after the newest row however old; never before the data
        first = max(min(first, max(have) + timedelta(days=1)), min(have))
    days = [first + timedelta(n) for n in range((today - first).days + 1)]
    days = [d for d in days if due_at(d, draw_time, delay_hours) <= now]
    judged = [(d, calendar.is_draw_day(d)) for d in days]
    missing = tuple(d for d, scheduled in judged
                    if d not in held and (expects(d) if expects else scheduled))
    recent = [due_at(d, draw_time, delay_hours) > now - FRESH for d in missing]
    return Due(
        first_checked=first, last_checked=days[-1] if days else None, overdue=missing,
        unverified=tuple(d for d, scheduled in judged if scheduled is None and d not in held),
        fresh=any(recent), no_data=not have, late=not all(recent))


def year_end_draw(expects: Callable[[date], bool], year: int) -> date | None:
    """The last scheduled draw day of a Gregorian year."""
    new_year = date(year + 1, 1, 1)
    return next((day for day in (new_year - timedelta(n) for n in range(1, 32))
                 if expects(day)), None)


def unfinished_years(stored: set[date], expects: Callable[[date], bool],
                     before: int) -> list[int]:
    """Gregorian years earlier than ``before``, oldest first, that have stored draws but
    not their last scheduled one."""
    return [year for year in sorted({day.year for day in stored if day.year < before})
            if (end := year_end_draw(expects, year)) and end not in stored]


def _lookback(stored: set[date], expects: Callable[[date], bool], today: date) -> int:
    """LOOKBACK_DAYS; while the last scheduled draw of an earlier year with stored draws is
    not stored, back to the day after the last stored draw of the oldest such year however
    old (SPEC 8.5)."""
    years = unfinished_years(stored, expects, today.year)
    if not years:
        return LOOKBACK_DAYS
    last = max(day for day in stored if day.year == years[0])
    return max(LOOKBACK_DAYS, (today - last).days - 1)


def check(game: str, stored: Iterable[date], waiting: Iterable[date], now: datetime,
          changes: routine.Exceptions, draw_time: str = routine.DRAW_TIME,
          delay_hours: float = routine.DELAY_HOURS) -> Due:
    """``overdue`` by the Owner's schedule: for the report, the health page and daily.py."""
    calendar, have = CALENDARS[game], set(stored)
    expects = partial(routine.expects_draw, game, calendar, changes=changes)
    lookback = _lookback(have, expects, now.astimezone(TAIPEI).date())
    return overdue(calendar, have, now, draw_time, delay_hours, lookback,
                   expects=expects, waiting=waiting)


def next_due(
    now: datetime, changes: Mapping[str, routine.Exceptions], games: Iterable[str] = CALENDARS,
    draw_time: str = routine.DRAW_TIME, delay_hours: float = routine.DELAY_HOURS,
) -> datetime | None:
    """When the next draw of any of ``games`` falls due; None if none within 60 days."""
    today, games = now.astimezone(TAIPEI).date(), tuple(games)
    for day in (today + timedelta(n) for n in range(-2, 60)):
        moment = due_at(day, draw_time, delay_hours)
        if moment > now and any(
                routine.expects_draw(game, CALENDARS[game], day,
                                     changes.get(game, routine.Exceptions()))
                for game in games):
            return moment
    return None


def run_missing(overdue_days: Iterable[date], attempt: datetime | None, now: datetime,
                draw_time: str = routine.DRAW_TIME,
                delay_hours: float = routine.DELAY_HOURS) -> bool:
    """An overdue draw is asked for daily at the update time; the last such run, if it
    is more than REPORT_GRACE ago, left no record."""
    days = sorted(overdue_days)
    if not days:
        return False
    slot = due_at((now - REPORT_GRACE).astimezone(TAIPEI).date(), draw_time, delay_hours)
    while slot > now - REPORT_GRACE:
        slot -= timedelta(days=1)
    return due_at(days[0], draw_time, delay_hours) <= slot and (
        attempt is None or attempt < slot)


def awaiting_dates(data_dir: Path, game: str) -> set[date]:
    """Dates held from the daily result page only: the yearly data have neither the date
    nor the period. A row they contradict does not count as held."""
    from .daily import read  # daily.py needs this module

    rows, yearly = read(data_dir, game)[0], data_dir / "observations" / f"draws_{game}.csv"
    if rows is None:
        return set()
    if yearly.is_file():
        rows = quality.compare(rows, draws.load_canonical(yearly.read_bytes()))[0]
    return {date.fromisoformat(d) for d in rows["draw_date"]}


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
        waiting = awaiting_dates(data_dir, game)
        due = check(game, stored_dates(data_dir, game), waiting, now, changes[game], draw_time,
                    delay_hours)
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
            # held from the daily page only, not confirmed by the yearly file yet
            "awaiting_yearly": sorted(d.isoformat() for d in waiting),
        }
    return out

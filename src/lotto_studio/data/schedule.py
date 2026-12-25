"""Official draw calendar (SPEC 8.2, D-025, D-033).

Read on 2026-12-24 from the issuer's announcements at lotto.ctbcbank.com.

Not verified: postponed or cancelled draws (no announcement title seen, which is
not an official statement that there were none); added draws in ROC 96-101; a
written weekday rule for ROC 113 on (Lotto: the announced period numbers of
113-116 agree with Tuesday/Friday; Super Lotto: not covered at all). ROC 116 was
announced before the year began, so later changes to it may exist. D-033
guards these: a year joins the next only if its draw count and last draw date
match this calendar.

CORROBORATION (D-052) is separate and is NOT an official calendar: it serves only
the boundary grade 「資料一致性佐證（非官方核實）」 (quality.py) on days no official rule
covers. A later official rule added to CALENDARS takes precedence day by day.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

BASE_URL = "https://lotto.ctbcbank.com/"
VERIFIED_ON = date(2026, 12, 24)
CALENDAR_VERSION = "2026-12-24.2"


@dataclass(frozen=True)
class ScheduleRule:
    """Regular draw weekdays (Monday=0) for a date range."""

    start: date
    end: date
    weekdays: frozenset[int]
    source_url: str
    verified_on: date


@dataclass(frozen=True)
class DrawCalendar:
    version: str
    rules: tuple[ScheduleRule, ...] = ()
    added: frozenset[date] = field(default_factory=frozenset)
    cancelled: frozenset[date] = field(default_factory=frozenset)
    launch: date | None = None  # no draws earlier in the launch year

    def is_draw_day(self, day: date) -> bool | None:
        """None when no rule, or more than one rule, covers the day."""
        if self.launch and day.year == self.launch.year and day < self.launch:
            return False
        hits = [r for r in self.rules if r.start <= day <= r.end]
        if len(hits) != 1:
            return None
        return day not in self.cancelled and (
            day in self.added or day.weekday() in hits[0].weekdays)

    def _days(self, first: date, last: date) -> list[date] | None:
        """Draw days in the range, or None if any day is unverified."""
        span = [first + timedelta(n) for n in range((last - first).days + 1)]
        flags = [self.is_draw_day(d) for d in span]
        if any(f is None for f in flags):
            return None
        return [d for d, f in zip(span, flags) if f]

    def adjacent(self, earlier: date, later: date) -> bool | None:
        """True if both are draw days with none in between; None if unverified."""
        if later <= earlier:
            return False
        days = self._days(earlier, later)
        return None if days is None else days == [earlier, later]

    def year_end(self, year: int) -> tuple[int, date] | None:
        """``(number of draws, last draw date)`` of a Gregorian year."""
        days = self._days(date(year, 1, 1), date(year, 12, 31))
        return (len(days), days[-1]) if days else None


@dataclass(frozen=True)
class CorroborationRule:
    """Unofficial weekday rule, checked against announced (period, date) anchors."""

    weekdays: frozenset[int]  # Monday=0
    basis: str
    anchors: tuple[tuple[str, date, str], ...]  # (period, date, source URL)


# Lunar New Year added Lotto draws: ROC year -> (announcement, "MMDD:sequence").
LOTTO_ADDED: dict[int, tuple[str, str]] = {
    102: ("news1011129",
          "0209:13 0210:14 0211:15"),
    103: ("news1021227-1",
          "0130:9 0201:11 0202:12 0203:13"),
    104: ("news1031219",
          "0218:15 0219:16 0221:18 0222:19 0223:20"),
    105: ("news1041211",
          "0207:12 0208:13 0210:15 0211:16 0213:18 0214:19"),
    106: ("news1051202",
          "0128:9 0129:10 0130:11 0201:13"),
    107: ("news1061212",
          "0215:14 0217:16 0218:17 0219:18"),
    108: ("news1071204",
          "0202:11 0203:12 0204:13 0206:15 0207:16 0209:18 0210:19"),
    109: ("news1081122",
          "0123:7 0125:9 0126:10 0127:11 0129:13 0130:14 0201:16 0202:17"),
    110: ("news1091202-1",
          "0210:13 0211:14 0213:16 0214:17 0215:18 0217:20 0218:21 0220:23 0221:24"),
    111: ("news1101130",
          "0129:9 0130:10 0131:11 0202:13 0203:14 0205:16 0206:17 0207:18 0209:20 0210:21"),
    112: ("news1111122",
          "0121:7 0122:8 0123:9 0125:11 0126:12 0128:14 0129:15 0130:16 0201:18 0202:19 0204:21 0205:22"),
    113: ("news1130116",
          "0207:12 0208:13 0210:15 0211:16 0212:17 0214:19 0215:20 0217:22 0218:23 0219:24 0221:26 0222:27 0224:29"),
    114: ("news1131126",
          "0125:8 0126:9 0127:10 0129:12 0130:13 0201:15 0202:16 0203:17 0205:19 0206:20 0208:22 0209:23 0210:24 0212:26"),
    115: ("news1141212",
          "0212:13 0214:15 0215:16 0216:17 0218:19 0219:20 0221:22 0222:23 0223:24 0225:26 0226:27 0228:29 0301:30 0302:31"),
    116: ("news1151201",
          "0201:10 0203:12 0204:13 0206:15 0207:16 0208:17 0210:19 0211:20 0213:22 0214:23 0215:24 0217:26 0218:27 0220:29"),
}


def announced(year: int) -> list[tuple[date, int]]:
    pairs = (item.split(":") for item in LOTTO_ADDED[year][1].split())
    return [(date(year + 1911, int(d[:2]), int(d[2:])), int(seq)) for d, seq in pairs]


def _rule(first: str, last: str, weekdays: set[int], page: str) -> ScheduleRule:
    return ScheduleRule(date.fromisoformat(first), date.fromisoformat(last),
                        frozenset(weekdays), f"{BASE_URL}{page}.htm", VERIFIED_ON)


CALENDARS: dict[str, DrawCalendar] = {
    "L": DrawCalendar(CALENDAR_VERSION, (
        _rule("2007-01-01", "2013-12-31", {1, 4}, "news951228"),
        _rule("2014-01-01", "2023-12-31", {1, 4}, "news1021227-2"),
        _rule("2024-01-01", "2026-12-31", {1, 4}, "news1141212"),
        _rule("2027-01-01", "2027-12-31", {1, 4}, "news1151201"),
    ), added=frozenset(d for year in LOTTO_ADDED for d, _ in announced(year))),
    "P": DrawCalendar(CALENDAR_VERSION, (
        _rule("2008-01-22", "2013-12-31", {0, 3}, "news970116_1"),
        _rule("2014-01-01", "2023-12-31", {0, 3}, "news1021227-2"),
    ), launch=date(2008, 1, 22)),
}


CORROBORATION: dict[str, CorroborationRule] = {
    "P": CorroborationRule(
        frozenset({0, 3}),
        "D-052 裁示；週一、四取自 D-049 固定排程設定，非官方出處核實",
        (("113000011", date(2024, 2, 5), f"{BASE_URL}news1130116.htm"),
         ("115000103", date(2026, 12, 24), f"{BASE_URL}result_all.htm")),
    ),
}

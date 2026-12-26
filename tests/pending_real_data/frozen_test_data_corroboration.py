"""D-052 year boundaries joined by data consistency (非官方核實).

EVERY ROW HERE IS MADE UP: the numbers are always 1-6 plus 7, source
"abstract-test". Only the periods and dates follow the Monday/Thursday pattern,
because the rule under test is about them. None of it is a draw record.
"""
from __future__ import annotations

import sys
import unittest
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402

from lotto_studio.data import draws, quality, schedule  # noqa: E402

COLS = ("period", "draw_date", *draws.MAIN, "extra")
SOURCES = {"abstract-test": quality.Source(official=True, analysis_confirmed=True)}
RULE = schedule.CORROBORATION["P"]
MADE_UP = ("1", "2", "3", "4", "5", "6")


def year(roc: int, count: int | None = None) -> list[tuple[str, str]]:
    """Made-up (period, date) rows on the Mondays and Thursdays of a year."""
    day, out = date(roc + 1911, 1, 1), []
    while day.year == roc + 1911 and len(out) != count:
        if day.weekday() in (0, 3):
            out.append((f"{roc}{len(out) + 1:06d}", day.isoformat()))
        day += timedelta(1)
    return out


def frame(rows: list[tuple[str, str]], game: str = "P", extra: str = "7",
          source: str = "abstract-test") -> pd.DataFrame:
    table = pd.DataFrame([(p, d, *MADE_UP, extra) for p, d in rows],
                         columns=list(COLS), dtype="string")
    return draws.normalise(table, game, {c: c for c in COLS}, "%Y-%m-%d", source,
                           "2000-01-02T00:00:00Z")


def assess(observations: pd.DataFrame, **kwargs: object) -> dict[str, object]:
    return quality.assess(observations, sources=SOURCES, **kwargs)[1]  # type: ignore[arg-type]


def anchors(*items: tuple[str, str]):  # type: ignore[no-untyped-def]
    changed = tuple((p, date.fromisoformat(d), "https://example.invalid/") for p, d in items)
    return mock.patch.dict(schedule.CORROBORATION, {"P": replace(RULE, anchors=changed)})


def official(first: str, last: str, **kwargs: object) -> schedule.DrawCalendar:
    """An abstract official calendar: the real P one plus one more covered range."""
    rule = schedule.ScheduleRule(date.fromisoformat(first), date.fromisoformat(last),
                                 frozenset({0, 3}), "https://example.invalid/",
                                 date(2000, 1, 1))
    real = schedule.CALENDARS["P"]
    return replace(real, rules=(*real.rules, rule), **kwargs)  # type: ignore[arg-type]


Y112, Y113 = year(112), year(113)  # 112 is officially covered, 113 on is not
SHORT = year(113, 14)


class CorroborationTest(unittest.TestCase):
    def assert_unjoined(self, rows: list[tuple[str, str]], **kwargs: object) -> None:
        result = assess(frame(rows), **kwargs)
        self.assertEqual(result["corroborated_boundaries"], [])
        self.assertEqual(result["unverified_boundaries"], [112])
        self.assertFalse(any("corroborated_boundaries" in s for s in result["segments"]))
        self.assertGreater(len(result["segments"]), 1)
        self.assertFalse(any(quality.CORROBORATION_GRADE in n for n in result["notes"]))

    def test_anchors_are_on_the_rule_weekdays(self) -> None:
        for period, day, url in RULE.anchors:
            with self.subTest(period=period):
                self.assertEqual(dict(year(int(period[:3])))[period], day.isoformat())
                self.assertTrue(url.startswith(schedule.BASE_URL))
        self.assertEqual(set(schedule.CORROBORATION), {"P"})

    def test_joins_and_stays_marked(self) -> None:
        rows = Y112 + Y113 + year(114) + year(115, 5)
        result = assess(frame(rows), first_period="112000001", today=date(2026, 1, 20))
        self.assertEqual(result["corroborated_boundaries"], [112, 113, 114])
        self.assertEqual(result["unverified_boundaries"], [112, 113, 114])
        self.assertEqual(result["status"], ["GAP_UNVERIFIED"])
        (segment,) = result["segments"]
        self.assertEqual((segment["rows"], segment["corroborated_boundaries"]),
                         (len(rows), [112, 113, 114]))
        self.assertEqual(result["verified_rows"], len(rows))
        (note,) = [n for n in result["notes"] if quality.CORROBORATION_GRADE in n]
        self.assertIn("112、113、114", note)

    def test_a_full_anchor_year_agrees(self) -> None:
        result = assess(frame(year(114) + year(115, 103)))  # anchor row present
        self.assertEqual(result["corroborated_boundaries"], [114])

    def test_earlier_year_must_be_complete_and_exact(self) -> None:
        moved = list(Y112)
        moved[10] = (moved[10][0], (date.fromisoformat(moved[10][1]) + timedelta(1)).isoformat())
        added = (f"112{len(Y112) + 1:06d}", "2023-12-31")
        cases = {
            "inner gap": Y112[:10] + Y112[11:],
            "one short": Y112[:-1],
            "first missing": Y112[1:],
            "one extra": [*Y112, added],
            "off weekday": moved,
        }
        for name, earlier in cases.items():
            with self.subTest(name):
                self.assert_unjoined(earlier + SHORT)

    def test_later_year_must_be_a_consistent_prefix(self) -> None:
        cases = {
            "starts at 2": SHORT[1:],
            "first on second day": [(SHORT[0][0], SHORT[1][1])],
            "inner gap": SHORT[:5] + SHORT[6:],
            "shifted date": [*SHORT[:-1], (SHORT[-1][0], "2024-02-20")],
        }
        for name, later in cases.items():
            with self.subTest(name):
                self.assert_unjoined(Y112 + later)

    def test_anchor_contradiction_or_absence(self) -> None:
        cases = {
            "none for these years": [("115000103", "2026-12-24")],
            "row present": [("113000011", "2024-02-08")],
            "beyond the rows": [("113000020", "2024-03-07"), ("113000021", "2024-03-12")],
            "beyond the complete year": [(f"112{len(Y112) + 1:06d}", "2023-12-31")],
            "one of two": [("113000011", "2024-02-05"), ("112000001", "2023-01-05")],
        }
        for name, items in cases.items():
            with self.subTest(name), anchors(*items):
                self.assert_unjoined(Y112 + SHORT)
        with anchors(("113000020", "2024-03-07")):  # agrees with the 20th expected day
            self.assertEqual(assess(frame(Y112 + SHORT))["corroborated_boundaries"], [112])

    def test_ineligible_quarantined_or_duplicated_rows(self) -> None:
        last = SHORT[-1:]
        unofficial = quality.union(frame(Y112 + SHORT[:-1]),
                                   frame(last, source="abstract-unregistered"))
        conflict = quality.union(frame(Y112 + SHORT), frame([Y112[5]], extra="8"))
        same_day = frame(Y112 + [*SHORT[:-1], (SHORT[-1][0], SHORT[-2][1])])
        for name, log in (("ineligible", unofficial), ("conflict", conflict),
                          ("two on one date", same_day)):
            with self.subTest(name):
                self.assertEqual(assess(log)["corroborated_boundaries"], [])

    def test_official_calendar_is_never_overridden(self) -> None:
        day = date.fromisoformat(SHORT[3][1])
        partial = ("2024-01-08", "2024-01-31")  # covered, but not the boundary itself
        year_end = date(2023, 12, 31)  # inside the really covered year 112
        real = schedule.CALENDARS["P"]
        for name, calendar in (
            ("cancels a day the data has", official(*partial, cancelled=frozenset({day}))),
            ("adds a day the data lacks",
             official(*partial, added=frozenset({day + timedelta(1)}))),
            ("adds a year-end draw", replace(real, added=frozenset({year_end}))),
        ):
            with self.subTest(name):
                self.assert_unjoined(Y112 + SHORT, calendar=calendar)
        # Once official rules cover the year they decide, without any corroboration.
        result = assess(frame(Y112 + SHORT), calendar=official("2024-01-01", "2024-12-31"))
        self.assertEqual((result["unverified_boundaries"], result["corroborated_boundaries"]),
                         ([], []))
        self.assertEqual([s["rows"] for s in result["segments"]], [len(Y112 + SHORT)])

    def test_lotto_is_unaffected(self) -> None:
        result = assess(frame(Y112 + SHORT, game="L"),
                        calendar=schedule.DrawCalendar("abstract-empty"))
        self.assertEqual((result["unverified_boundaries"], result["corroborated_boundaries"]),
                         ([112], []))
        self.assertEqual([s["rows"] for s in result["segments"]], [len(Y112), len(SHORT)])
        self.assertFalse(any(quality.CORROBORATION_GRADE in n for n in result["notes"]))


if __name__ == "__main__":
    unittest.main()

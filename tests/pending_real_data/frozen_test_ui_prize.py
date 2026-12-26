"""Hit counting. All numbers here are abstract test input, not draws."""
from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.ui.prize import (NOT_WON, TIER_UNVERIFIED, draw_problem, match,  # noqa: E402
                                   read_period, rule_notes, tier_labels,
                                   unverified_reason)

DRAW = [1, 2, 3, 4, 5, 6]


def ticket(main: list[int], second: int | None = None) -> dict:
    return {"main": main, "second": second}


class PrizeTest(unittest.TestCase):
    def test_lotto_counts_hits_and_special(self) -> None:
        records = [ticket(DRAW), ticket([1, 2, 7, 8, 9, 10]), ticket([11, 12, 13, 14, 15, 16])]
        self.assertEqual(match("L", records, DRAW, 7), ([6, 2, 0], [False, True, False]))

    def test_power_counts_hits_and_second_zone(self) -> None:
        records = [ticket(DRAW, 8), ticket([8, 9, 10, 11, 12, 13], 1)]
        # second zone 8 is independent of first-zone number 8
        self.assertEqual(match("P", records, DRAW, 8), ([6, 0], [True, False]))

    def test_no_records(self) -> None:
        self.assertEqual(match("P", [], DRAW, 1), ([], []))

    def test_incomplete_or_illegal_draw_is_refused(self) -> None:
        for game, main, extra in (("L", DRAW[:5], 7), ("L", DRAW, None), ("L", DRAW, 6),
                                  ("L", DRAW, 50), ("L", [1, 1, 2, 3, 4, 5], 7),
                                  ("P", [1, 2, 3, 4, 5, 39], 1), ("P", DRAW, 9)):
            with self.subTest(game=game, main=main, extra=extra):
                self.assertIsNotNone(draw_problem(game, main, extra))
                with self.assertRaises(ValueError):
                    match(game, [], main, extra)
        self.assertIsNone(draw_problem("P", DRAW, 6))


class TierTest(unittest.TestCase):
    """Period numbers only select a rule table; no draw results are involved."""

    def test_period_format(self) -> None:
        self.assertEqual(read_period(""), (None, None))
        self.assertEqual(read_period("   "), (None, None))
        self.assertEqual(read_period(" 112000001 "), ("112000001", None))
        for text in ("11200001", "1120000011", "112000000", "112-00001", "abcdefghi",
                     "１１２００００００１", "-12000001", "1.2e8"):
            with self.subTest(text=text):
                period, problem = read_period(text)
                self.assertIsNone(period)
                self.assertIn("格式不正確", problem)

    def test_a_mistyped_future_year_is_refused(self) -> None:
        this_year = date.today().year - 1911
        for year, accepted in ((this_year, True), (this_year + 1, True), (this_year + 2, False), (915, False)):
            period = f"{year:03d}000001"
            with self.subTest(period=period):
                self.assertEqual(read_period(period)[0], period if accepted else None)
                if not accepted:
                    self.assertIn("尚未到", unverified_reason("L", period))
                    self.assertNotIn("頭獎", tier_labels("L", period, [6], [False]))

    def test_verified_periods_name_the_tier(self) -> None:
        hits, bonus = [6, 5, 3, 2, 2, 0], [False, True, False, True, False, False]
        self.assertEqual(tier_labels("L", "112000001", hits, bonus),
                         ["頭獎", "貳獎", "普獎", "柒獎", NOT_WON, NOT_WON])
        # the older table has no tier for two numbers plus the special number
        self.assertEqual(tier_labels("L", "100000001", [2], [True]), [NOT_WON])
        self.assertEqual(tier_labels("P", "112000001", [6, 3, 1, 1], [True, False, True, False]),
                         ["頭獎", "玖獎", "普獎", NOT_WON])
        for period in ("113000001", "115000050"):
            self.assertEqual(tier_labels("L", period, hits, bonus),
                             ["頭獎", "貳獎", "普獎", "柒獎", NOT_WON, NOT_WON])
            self.assertEqual(tier_labels("P", period, [6, 3, 1, 1], [True, False, True, False]),
                             ["頭獎", "玖獎", "普獎", NOT_WON])

    def test_rule_notes_show_the_edition_and_the_last_check(self) -> None:
        self.assertEqual(rule_notes("L", ["113000001", "103000081", "113000001"]),
                         "103000081～112000116；規則版本日期 2014-07-22，最後核對日 2026-12-24｜"
                         "113000001 起，變更以中信銀行公告為準；規則版本日期 2024-01-01，"
                         "最後核對日 2026-12-25")
        self.assertEqual(rule_notes("L", []), "")

    def test_boundaries_and_unverified_reasons(self) -> None:
        for game, period in (("L", "096000001"), ("L", "112000116"), ("P", "097000001"),
                             ("P", "112000104"), ("L", "113000001"), ("P", "113000001"),
                             ("L", "115000001"), ("P", "115000001")):
            self.assertIsNone(unverified_reason(game, period), period)
        for game, period, word in (("L", "112000117", "不在"), ("P", "112000105", "不在"),
                                   ("L", "112999999", "113000001 起"),
                                   ("P", "112999999", "113000001 起"),
                                   ("L", "095000001", "早於"), ("P", "096000001", "早於"),
                                   ("L", "", "未輸入"), ("L", "112", "格式不正確")):
            with self.subTest(game=game, period=period):
                self.assertIn(word, unverified_reason(game, period))
                self.assertEqual(tier_labels(game, period, [6], [True]), [TIER_UNVERIFIED])

    def test_no_tickets(self) -> None:
        self.assertEqual(tier_labels("L", "112000001", [], []), [])


if __name__ == "__main__":
    unittest.main()

"""Versioned prize tiers: rule boundaries and combinatorics, no draw data."""
from __future__ import annotations

import sys
import unittest
from math import comb
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.domain.prizes import (NO_PRIZE, NOT_VERIFIED, TABLES, UNVERIFIED_RANK,  # noqa: E402
                                        VERIFIED, VERIFIED_ON, grade, period_status, prize_table,
                                        tier_name)


def named(game, period, hits, extra):
    return tier_name(game, period, int(grade(game, period, hits, extra)))


class PeriodBoundaryTest(unittest.TestCase):
    def test_each_period_picks_its_own_table(self):
        for game, period, size in (
                ("L", "096000001", 7), ("L", "103000080", 7), ("L", "103000081", 8), ("L", "112000116", 8),
                ("P", "097000001", 9), ("P", "099000071", 9), ("P", "099000072", 10), ("P", "112000104", 10)):
            with self.subTest(game=game, period=period):
                self.assertEqual(len(prize_table(game, period).tiers), size)
                self.assertEqual(period_status(game, period), VERIFIED)

    def test_unknown_periods_are_not_verified_and_borrow_nothing(self):
        unknown = [("L", p) for p in ("095000104", "112000117", "113000001", "115000050")]
        unknown += [("P", p) for p in ("096000104", "112000105", "113000001")]
        unknown += [("L", p) for p in ("", "103000000", "10300081", "1030000810", "abc", "１０３０００081", None)]
        for game, period in unknown:
            with self.subTest(game=game, period=period):
                self.assertIsNone(prize_table(game, period))
                self.assertEqual(period_status(game, period), NOT_VERIFIED)
                self.assertEqual(int(grade(game, str(period), 6, True)), UNVERIFIED_RANK)
                self.assertIsNone(tier_name(game, period, 1))

    def test_rule_changes(self):
        self.assertIsNone(named("L", "103000080", 2, True))
        self.assertEqual(named("L", "103000081", 2, True), "柒獎")
        self.assertEqual(int(grade("L", "103000080", 3, False)), 7)
        self.assertEqual(int(grade("L", "103000081", 3, False)), 8)
        self.assertEqual({named("L", p, 3, False) for p in ("103000080", "103000081")}, {"普獎"})
        self.assertIsNone(named("P", "099000071", 3, False))
        self.assertEqual(named("P", "099000072", 3, False), "玖獎")
        self.assertEqual(int(grade("P", "099000071", 1, True)), 9)
        self.assertEqual(int(grade("P", "099000072", 1, True)), 10)

    def test_tables_are_contiguous_and_carry_their_evidence(self):
        for game in ("L", "P"):
            first, second = [t for t in TABLES if t.game == game]
            self.assertEqual(int(first.last_period) + 1, int(second.first_period))
        for table in TABLES:
            self.assertEqual(table.verified_on, VERIFIED_ON)
            self.assertTrue(table.sources)
            self.assertTrue(all(s.startswith("https://lotto.ctbcbank.com/news") for s in table.sources))


class GradingTest(unittest.TestCase):
    def test_latest_tables_give_the_spec_combination_counts(self):
        counts = {"L": {}, "P": {}}
        for x in range(7):
            for y in (False, True):
                # 大樂透 SPEC 4.2: 6 drawn, 1 special, 42 others; 威力彩: second zone 1 hit of 8
                ways = {"L": comb(6, x) * comb(42, 6 - x - y) if x + y <= 6 else 0,
                        "P": comb(6, x) * comb(32, 6 - x) * (1 if y else 7)}
                for game, period in (("L", "112000116"), ("P", "112000104")):
                    rank = int(grade(game, period, x, y))
                    counts[game][rank] = counts[game].get(rank, 0) + ways[game]
        self.assertEqual([counts["L"][r] for r in range(1, 9)],
                         [1, 6, 252, 630, 12915, 17220, 172200, 229600])
        self.assertEqual([counts["P"][r] for r in range(1, 11)],
                         [1, 7, 192, 1344, 7440, 52080, 99200, 539400, 694400, 1208256])
        self.assertEqual(sum(counts["L"].values()), comb(49, 6))
        self.assertEqual(sum(counts["P"].values()), comb(38, 6) * 8)

    def test_batch_over_periods_and_tickets(self):
        periods = np.array(["096000001", "103000081", "113000001"])
        hits = np.array([[2], [3], [0]])          # three tickets
        extra = np.array([[True], [False], [True]])
        result = grade("L", periods, hits, extra)  # ticket x draw
        self.assertEqual(result.dtype, np.int8)
        self.assertEqual(result.tolist(), [[NO_PRIZE, 7, -1], [7, 8, -1], [NO_PRIZE, NO_PRIZE, -1]])
        for i in range(3):
            for j, period in enumerate(periods.tolist()):
                self.assertEqual(result[i, j], grade("L", period, hits[i, 0], extra[i, 0]))

    def test_empty_input(self):
        self.assertEqual(grade("P", [], [], []).tolist(), [])

    def test_bad_input_is_rejected(self):
        for args in (("X", "103000081", 3, False), ("L", "103000081", 7, False), ("L", "103000081", -1, False),
                     ("L", "103000081", 3.0, False), ("L", "103000081", 3, 1)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                grade(*args)


if __name__ == "__main__":
    unittest.main()

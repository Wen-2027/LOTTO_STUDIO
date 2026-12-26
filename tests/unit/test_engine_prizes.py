"""Versioned prize tiers: rule boundaries and combinatorics, no draw data (D-089).

Every period id is a bound written in the shipped rule tables (TABLES); none is typed here.
Hit counts run over their whole range.
"""
from __future__ import annotations

import sys
import unittest
from math import comb
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.domain.prizes import (NO_PRIZE, TABLES, VERIFIED,  # noqa: E402
                                        VERIFIED_ON, grade, period_status, prize_table,
                                        tier_name)

# per game: the two older tables and the newest one, in order
OF = {game: [t for t in TABLES if t.game == game] for game in ("L", "P")}


def named(game, period, hits, extra):
    return tier_name(game, period, int(grade(game, period, hits, extra)))


class PeriodBoundaryTest(unittest.TestCase):
    def test_each_period_picks_its_own_table(self):
        for game, tables in OF.items():
            for table in tables:
                for period in filter(None, (table.first_period, table.last_period)):
                    with self.subTest(game=game, period=period):
                        self.assertIs(prize_table(game, period), table)
                        self.assertEqual(period_status(game, period), VERIFIED)

    def test_rule_changes(self):
        (old, new, _), (before, after, _) = OF["L"], OF["P"]
        last, first = old.last_period, new.first_period
        self.assertIsNone(named("L", last, 2, True))
        self.assertEqual(named("L", first, 2, True), "柒獎")
        self.assertEqual(int(grade("L", last, 3, False)), 7)
        self.assertEqual(int(grade("L", first, 3, False)), 8)
        self.assertEqual({named("L", p, 3, False) for p in (last, first)}, {"普獎"})
        last, first = before.last_period, after.first_period
        self.assertIsNone(named("P", last, 3, False))
        self.assertEqual(named("P", first, 3, False), "玖獎")
        self.assertEqual(int(grade("P", last, 1, True)), 9)
        self.assertEqual(int(grade("P", first, 1, True)), 10)

    def test_tables_are_in_order_and_carry_their_evidence(self):
        for game, (first, second, newest) in OF.items():
            with self.subTest(game=game):
                self.assertEqual(int(first.last_period) + 1, int(second.first_period))
                self.assertLess(int(second.last_period), int(newest.first_period))
                for table in (first, second):
                    self.assertEqual(table.verified_on, VERIFIED_ON)
                    self.assertTrue(table.sources)
                    self.assertTrue(all(s.startswith("https://lotto.ctbcbank.com/news")
                                        for s in table.sources))
                # one document covers both games; it names no last period
                self.assertIsNone(newest.last_period)
                self.assertTrue(newest.issued_on and newest.verified_on)
                self.assertEqual(len(newest.sources), 1)
                self.assertTrue(newest.sources[0].startswith(
                    "https://www.taiwanlottery.com/TLC_WEB/PDF/"))

    def test_rules_from_113_row_by_row(self):
        # (tier, first-zone hits, special / second number) as printed in the official document;
        # 大樂透 prints "6" for 頭獎 only: with six hits the special number cannot be hit
        printed = {
            "L": [("頭獎", 6, None), ("貳獎", 5, True), ("參獎", 5, False), ("肆獎", 4, True),
                  ("伍獎", 4, False), ("陸獎", 3, True), ("柒獎", 2, True), ("普獎", 3, False)],
            "P": [("頭獎", 6, True), ("貳獎", 6, False), ("參獎", 5, True), ("肆獎", 5, False),
                  ("伍獎", 4, True), ("陸獎", 4, False), ("柒獎", 3, True), ("捌獎", 2, True),
                  ("玖獎", 3, False), ("普獎", 1, True)]}
        for game, rows in printed.items():
            period = OF[game][-1].first_period
            table = prize_table(game, period)
            self.assertEqual([(t.name, t.hits, t.extra) for t in table.tiers], rows)
            wins = {(hits, extra): name for name, hits, either in rows
                    for extra in ((False, True) if either is None else (either,))}
            for hits in range(7):
                for extra in (False, True):
                    with self.subTest(game=game, hits=hits, extra=extra):
                        self.assertEqual(named(game, period, hits, extra), wins.get((hits, extra)))


class GradingTest(unittest.TestCase):
    def test_eight_and_ten_tier_tables_give_the_spec_combination_counts(self):
        expected = {"L": [1, 6, 252, 630, 12915, 17220, 172200, 229600],
                    "P": [1, 7, 192, 1344, 7440, 52080, 99200, 539400, 694400, 1208256]}
        total = {"L": comb(49, 6), "P": comb(38, 6) * 8}
        for game, tables in OF.items():
            for period in (tables[1].last_period, tables[2].first_period):
                with self.subTest(game=game, period=period):
                    counts = {}
                    for x in range(7):
                        for y in (False, True):
                            # 大樂透 SPEC 4.2: 6 drawn, 1 special, 42 others; 威力彩: 1 of 8
                            ways = {"L": comb(6, x) * comb(42, 6 - x - y) if x + y <= 6 else 0,
                                    "P": comb(6, x) * comb(32, 6 - x) * (1 if y else 7)}[game]
                            rank = int(grade(game, period, x, y))
                            counts[rank] = counts.get(rank, 0) + ways
                    self.assertEqual([counts[r] for r in range(1, len(expected[game]) + 1)],
                                     expected[game])
                    self.assertEqual(sum(counts.values()), total[game])

    def test_batch_over_periods_and_tickets(self):
        """Every hit count against every table bound at once equals one at a time."""
        for game, tables in OF.items():
            periods = np.array([t.first_period for t in tables])
            cells = [(x, y) for x in range(7) for y in (False, True)]
            hits = np.array([[x] for x, _ in cells])
            extra = np.array([[y] for _, y in cells])
            result = grade(game, periods, hits, extra)  # cell x period
            self.assertEqual(result.dtype, np.int8)
            self.assertEqual(result.shape, (len(cells), len(tables)))
            self.assertGreaterEqual(int(result.min()), NO_PRIZE)
            for i, (x, y) in enumerate(cells):
                for j, period in enumerate(periods.tolist()):
                    self.assertEqual(result[i, j], grade(game, period, x, y))

    def test_empty_input(self):
        self.assertEqual(grade("P", [], [], []).tolist(), [])


if __name__ == "__main__":
    unittest.main()

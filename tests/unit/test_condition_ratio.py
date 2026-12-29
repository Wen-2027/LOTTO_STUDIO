"""T-83: the exact parts of the condition test (ARCHITECTURE 6.6); no draw is made up.

What depends on a history is checked on real data by scripts/research_check.py.
"""
from __future__ import annotations

import math
import sys
import unittest
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.backtest import condition_ratio, exclusion  # noqa: E402

N = {"L": 49, "P": 38}


class ConditionRatioTests(unittest.TestCase):
    def test_counted_shares_match_independent_closed_forms(self) -> None:
        for game, n in N.items():
            request = condition_ratio.request_for(game)
            share = condition_ratio.fixed_shares(game, request)
            p = {cid: c.params for cid, c in request.conditions.items()}
            with self.subTest(game=game):
                self.assertEqual(share["S02"], condition_ratio.share_of(
                    n, (n + 1) // 2, p["S02"]["range"]))
                big = p["S05"]["big"]
                self.assertEqual(share["S05"], condition_ratio.share_of(
                    n, n - p["S05"]["tau"], (min(big), max(big))))
                lo, hi = p["S11"]["range"]  # a span s leaves n-s places and 4 of s-1 between
                self.assertEqual(share["S11"], sum(
                    (n - s) * comb(s - 1, 4) for s in range(lo, hi + 1)) / comb(n, 6))
                ways = [[0] * (6 * n + 1) for _ in range(7)]  # [numbers taken][their sum]
                ways[0][0] = 1
                for x in range(1, n + 1):
                    for k in range(6, 0, -1):
                        for total in range(6 * n, x - 1, -1):
                            ways[k][total] += ways[k - 1][total - x]
                lo, hi = p["S03"]["range"]
                self.assertEqual(share["S03"], sum(ways[6][lo:hi + 1]) / comb(n, 6))
                self.assertTrue(all(0 < share[c] <= 1 for c in condition_ratio.FIXED))

    def test_two_groups_cover_the_sample_space(self) -> None:
        for n in N.values():
            self.assertAlmostEqual(condition_ratio.share_of_two(n, 9, 14, (0, 6), (0, 6)), 1.0)
            self.assertAlmostEqual(
                condition_ratio.share_of_two(n, 9, 14, (0, 3), (0, 6)),
                condition_ratio.share_of(n, 9, (0, 3)))

    def test_one_period_ratio_has_mean_one(self) -> None:
        for phi in condition_ratio.PHIS:
            for pi in (1e-6, 0.1, 0.5, 0.9, 1 - 1e-6):
                yes, no = condition_ratio.log_ratios([1, 0], [pi, pi], phi)
                self.assertAlmostEqual(pi * math.exp(yes) + (1 - pi) * math.exp(no), 1.0,
                                       places=12)

    def test_nothing_to_learn_where_the_outcome_is_certain_or_unknown(self) -> None:
        got = condition_ratio.log_ratios([1, 0, 1], [1.0, 0.0, math.nan], 1.5)
        self.assertEqual(got.tolist(), [0.0, 0.0, 0.0])

    def test_retirement_is_a_supermartingale_for_any_larger_effect(self) -> None:
        low = condition_ratio.RETIRE_PHI
        for true in (low, 1.5, 2.0, 5.0):
            for pi in (0.05, 0.5, 0.95):
                rho = true * pi / (1 - pi + true * pi)
                yes, no = condition_ratio.log_ratios([1, 0], [pi, pi], low)
                self.assertLessEqual(rho * math.exp(-yes) + (1 - rho) * math.exp(-no),
                                     1 + 1e-12)

    def test_a_condition_is_retired_exactly_from_the_registered_figures(self) -> None:
        """Totals set at the registered lines and one step below (T-212); arithmetic only,
        no period stands behind them."""
        support, retire = math.log(3240), math.log(20)
        under_support, under_retire = (math.nextafter(x, 0.0) for x in (support, retire))
        for triggers, peak, worst, rating in (
                (100, support, retire, exclusion.RETIRED),
                (100, under_support, retire, exclusion.RETIRED),
                (100, support, under_retire, exclusion.SUPPORTED),
                (100, under_support, under_retire, exclusion.NOT_BEYOND_CHANCE),
                (99, support, retire, exclusion.TOO_FEW)):
            with self.subTest(triggers=triggers, peak=peak, worst=worst):
                test = condition_ratio.Running("S02")
                test.triggers, test.peak, test.worst = triggers, peak, worst
                self.assertEqual(test.finding().rating, rating)

    def test_the_weighting_has_mean_one_for_any_number_of_neighbours(self) -> None:
        for game, n in N.items():
            table = exclusion.log_ratios(game, 1 + condition_ratio.S01_BETA)
            for k in range(n - 5):
                mean = math.fsum(comb(k, h) * comb(n - k, 6 - h) / comb(n, 6)
                                 * math.exp(table[k, h]) for h in range(min(k, 6) + 1))
                self.assertAlmostEqual(mean, 1.0, places=9, msg=(game, k))

    def test_no_history_rates_nothing(self) -> None:
        for game in N:
            series = condition_ratio.observe(game, ())
            self.assertEqual(len(series), 14)
            for cid, got in series.items():
                found = condition_ratio.assess(game, cid, [got])
                self.assertEqual((found.triggers, found.rating), (0, exclusion.TOO_FEW))


if __name__ == "__main__":
    unittest.main()

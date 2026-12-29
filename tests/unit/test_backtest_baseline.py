"""Invariants of the exact random-ticket baseline (SPEC 6.2, D-089): no draw of any kind.

Only the game rules, the switches and counts of periods go in; every expected value is a
closed form of SPEC 4.2 / 6.2.
"""
from __future__ import annotations

import math
import sys
import unittest
from collections import Counter
from math import comb
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.backtest import (Distribution, cell_pmf, period_pmf,  # noqa: E402
                                   tier_probabilities, union_hit_moments)
from lotto_studio.backtest.baseline import grouped_baseline, grouped_checks  # noqa: E402
from lotto_studio.domain.games import GAMES, PICK  # noqa: E402
from lotto_studio.domain.prizes import TABLES  # noqa: E402

HITS = np.repeat(np.arange(PICK + 1)[:, None], 2, axis=1)
EXTRA = np.repeat(np.arange(2)[None, :], PICK + 1, axis=0)
SWITCHES = [(h4, h6) for h4 in (True, False) for h6 in (True, False)]


def allowed(game: str, h4: bool, h6: bool) -> range:
    cap = GAMES[game].n // PICK if h4 else 50
    return range(1, (min(cap, 8) if game == "P" and h6 else cap) + 1)


def law(game: str, m: int, values: np.ndarray, h4: bool = True, h6: bool = True) -> np.ndarray:
    return period_pmf(game, m, values, h4_disjoint=h4, h6_second_disjoint=h6)


def moments(pmf: np.ndarray, offset: int = 0) -> tuple[float, float]:
    x = offset + np.arange(pmf.size)
    mean = float(x @ pmf)
    return mean, float(((x - mean) ** 2) @ pmf)


def binomial(trials: int, p: float) -> np.ndarray:
    return np.array([math.exp(math.lgamma(trials + 1) - math.lgamma(k + 1)
                              - math.lgamma(trials - k + 1) + k * math.log(p)
                              + (trials - k) * math.log1p(-p)) for k in range(trials + 1)])


def tier_values():
    """(game, tier name, [x][y] indicator, single-ticket probability) of every table."""
    for table in TABLES:
        chances = tier_probabilities(table.game, table)
        for rank, tier in enumerate(table.tiers, 1):
            yield table.game, tier.name, (table.ranks() == rank).astype(int), chances[tier.name]


class PeriodLawTest(unittest.TestCase):
    def test_every_allowed_setting_is_a_distribution_with_the_single_ticket_mean(self) -> None:
        for game in ("L", "P"):
            cells = cell_pmf(game)
            for h4, h6 in SWITCHES:
                for m in (1, 2, max(allowed(game, h4, h6))):
                    for values in (HITS, EXTRA):
                        with self.subTest(game=game, h4=h4, h6=h6, m=m):
                            pmf = law(game, m, values, h4, h6)
                            self.assertTrue((pmf >= 0).all())
                            self.assertAlmostEqual(pmf.sum(), 1.0, places=12)
                            self.assertAlmostEqual(moments(pmf)[0],
                                                   m * float((cells * values).sum()), places=9)

    def test_disjoint_total_hits_are_the_union_hypergeometric(self) -> None:
        for game in ("L", "P"):
            n = GAMES[game].n
            for h6 in (True, False):
                for m in allowed(game, True, h6):
                    covered = PICK * m
                    wanted = [comb(covered, s) * comb(n - covered, PICK - s) / comb(n, PICK)
                              for s in range(PICK + 1)]
                    pmf = law(game, m, HITS, True, h6)
                    np.testing.assert_allclose(pmf[:PICK + 1], wanted, rtol=1e-12)
                    self.assertEqual(float(pmf[PICK + 1:].sum()), 0.0)
                    mean, variance = moments(pmf)
                    want_mean, want_variance = union_hit_moments(game, [covered])
                    self.assertAlmostEqual(mean, 36 * m / n, places=12)
                    self.assertAlmostEqual(mean, want_mean, places=12)
                    self.assertAlmostEqual(variance, want_variance, places=11)

    def test_extra_number_laws(self) -> None:
        for h6 in (True, False):
            for m in (1, 5, 8):  # 大樂透: at most one disjoint ticket holds the special
                np.testing.assert_allclose(law("L", m, EXTRA, True, h6)[:2],
                                           [1 - 6 * m / 49, 6 * m / 49], rtol=1e-12)
            np.testing.assert_allclose(law("L", 7, EXTRA, False, h6), binomial(7, 6 / 49),
                                       rtol=1e-11)
        for h4 in (True, False):
            for m in (1, 3, 6):
                np.testing.assert_allclose(law("P", m, EXTRA, h4, True)[:2],
                                           [1 - m / 8, m / 8], rtol=1e-12)
                np.testing.assert_allclose(law("P", m, EXTRA, h4, False), binomial(m, 1 / 8),
                                           rtol=1e-11)

    def test_one_ticket_is_the_table_of_spec_4_2_under_every_switch(self) -> None:
        for game in ("L", "P"):
            for h4, h6 in SWITCHES:
                np.testing.assert_allclose(law(game, 1, HITS, h4, h6), cell_pmf(game).sum(axis=1),
                                           rtol=1e-12)
        for game, name, values, p in tier_values():
            for h4, h6 in SWITCHES:
                with self.subTest(game=game, tier=name, h4=h4, h6=h6):
                    np.testing.assert_allclose(law(game, 1, values, h4, h6), [1 - p, p],
                                               rtol=1e-11)

    def test_dependence_between_two_disjoint_tickets_in_one_tier(self) -> None:
        for game, name, values, p in tier_values():
            n, both = GAMES[game].n, 0.0
            for (a, u), mark in np.ndenumerate(values):
                for (b, v), other in np.ndenumerate(values):
                    if not (mark and other) or a + b > PICK or (u and v):
                        continue  # two disjoint tickets never share the extra number
                    first = comb(6, a) * comb(6, b) * comb(n - 12, 6 - a - b) / comb(n, 6)
                    if game == "L":
                        holds, rest = (6 - a, 6 - b), n - 6
                        extra = (holds[0] if u else holds[1] if v else rest - sum(holds)) / rest
                    else:
                        extra = 1 / 8 if u or v else 6 / 8
                    both += first * extra
            for m in (2, 6):
                want = m * p * (1 - p) + m * (m - 1) * (both - p * p)
                mean, variance = moments(law(game, m, values))
                self.assertAlmostEqual(mean / (m * p), 1.0, places=10, msg=name)
                self.assertAlmostEqual(variance / want, 1.0, places=8, msg=name)


class ManyPeriodsTest(unittest.TestCase):
    def test_mean_and_variance_add_over_periods(self) -> None:
        for game, h4, sizes in (("L", True, (1, 8)), ("P", True, (3, 6)), ("L", False, (2, 20))):
            laws = [law(game, m, HITS, h4) for m in sizes]
            periods = Counter({tuple(laws[0]): 700, tuple(laws[1]): 91})
            total = Distribution.of(periods, 0.0)
            self.assertAlmostEqual(total.pmf.sum(), 1.0, places=12)
            self.assertTrue((total.pmf >= 0).all())
            mean, variance = moments(total.pmf, total.offset)
            parts = [(moments(one), count) for one, count in zip(laws, (700, 91))]
            self.assertAlmostEqual(mean / sum(c * m for (m, _), c in parts), 1.0, places=10)
            self.assertAlmostEqual(variance / sum(c * v for (_, v), c in parts), 1.0, places=9)

    def test_independent_tickets_are_binomial_in_m_times_t(self) -> None:
        for game, name, values, p in tier_values():
            if name not in ("普獎", "陸獎"):
                continue
            total = Distribution.of(Counter({tuple(law(game, 5, values, False, False)): 200}), 0.0)
            wanted = binomial(1000, p)[total.offset:total.offset + total.pmf.size]
            # tails included: relative down to the cut, then within the mass it may lose
            np.testing.assert_allclose(total.pmf, wanted, rtol=1e-9, atol=1e-35)

    def test_t_fold_disjoint_hits_match_the_fold_of_one_period(self) -> None:
        one = law("P", 6, HITS)
        want = np.ones(1)
        for _ in range(64):
            want = np.convolve(want, one)
        total = Distribution.of(Counter({tuple(one): 64}), 0.0)
        np.testing.assert_allclose(total.pmf, want[total.offset:total.offset + total.pmf.size],
                                   rtol=1e-10, atol=1e-35)
        self.assertLess(want.sum() - want[total.offset:total.offset + total.pmf.size].sum(), 1e-30)


class BonferroniTest(unittest.TestCase):
    def test_comparing_more_settings_makes_the_level_stricter(self) -> None:
        """Counts only (T-213): one ticket in each of 500 periods, one test. The total asked
        about is taken from the exact law: the first whose p-value is under 0.05."""
        groups = Counter({(1, None, False): 500})
        baseline = grouped_baseline("L", groups, [])
        law = baseline.total_hits
        total = next(k for k in range(math.ceil(law.expected), law.offset + law.pmf.size)
                     if law.p_value(k) < 0.05)
        self.assertTrue(0.05 / 10 <= law.p_value(total) < 0.05)
        for configurations, significant in ((1, True), (10, False)):
            with self.subTest(configurations=configurations):
                [check] = grouped_checks("L", total, 0, {}, groups, baseline, alpha=0.05,
                                         configurations=configurations)
                self.assertEqual(check.significant, significant)


class TailConventionTest(unittest.TestCase):
    def test_doubled_smaller_tail_and_central_interval(self) -> None:
        coin = Distribution(3, binomial(10, 0.5), 8.0)  # values 3..13
        self.assertAlmostEqual(coin.p_value(4), 2 * 11 / 1024)
        self.assertAlmostEqual(coin.p_value(12), 2 * 11 / 1024)
        self.assertEqual(coin.p_value(8), 1.0)
        self.assertEqual((coin.p_value(2), coin.p_value(14)), (0.0, 0.0))
        self.assertEqual(coin.interval(0.999), (3, 13))  # 1/1024 > 0.0005 on each side
        self.assertEqual(coin.interval(0.9), (5, 11))

    def test_no_period_at_all_is_certain(self) -> None:
        nothing = Distribution.of(Counter(), 0.0)
        self.assertEqual((nothing.offset, nothing.pmf.tolist(), nothing.p_value(0)), (0, [1.0], 1.0))



if __name__ == "__main__":
    unittest.main()

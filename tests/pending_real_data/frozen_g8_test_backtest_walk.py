"""Back-test parts that need no draw record (D-086): chance model, settings, empty data.

Nothing here judges a period. Look-ahead, grading and the report need real draws and have
no automated test (see the T-59 report).
"""
from __future__ import annotations

import unittest
from math import comb
from unittest import mock

from test_engine_support import only

from lotto_studio.backtest import (EngineStrategy, binomial_two_sided, cell_pmf,
                                   random_strategy, tier_probabilities, union_hit_moments,
                                   walk_forward)
from lotto_studio.domain.prizes import TABLES
from lotto_studio.engine import api

LATEST = {game: [t for t in TABLES if t.game == game][-1] for game in ("L", "P")}
# at most 3 disjoint tickets fit the locked S05, so six of them need relaxing and refining
SHORT = only(S05={"big": [6]}, S11={"range": [29, 32]}, S02={"range": [0, 6]},
             S03={"range": [21, 213]})
SHORT["S05"]["locked"] = True


class ChanceTest(unittest.TestCase):
    def test_probabilities_match_the_combination_counts(self) -> None:
        for game in ("L", "P"):
            self.assertAlmostEqual(cell_pmf(game).sum(), 1.0)
        l, p = tier_probabilities("L", LATEST["L"]), tier_probabilities("P", LATEST["P"])
        self.assertAlmostEqual(l["柒獎"] * comb(49, 6), 172_200)
        self.assertAlmostEqual(l["普獎"] * comb(49, 6), 229_600)
        self.assertAlmostEqual(p["普獎"] * comb(38, 6) * 8, 1_208_256)

    def test_union_hit_moments_are_hypergeometric(self) -> None:
        for game, n in (("L", 49), ("P", 38)):
            for covered in (6, 36):
                pmf = [comb(covered, x) * comb(n - covered, 6 - x) / comb(n, 6) for x in range(7)]
                mean = sum(x * p for x, p in enumerate(pmf))
                variance = sum((x - mean) ** 2 * p for x, p in enumerate(pmf))
                got = union_hit_moments(game, [covered] * 3)
                self.assertAlmostEqual(got[0], 3 * mean)
                self.assertAlmostEqual(got[1], 3 * variance)

    def test_binomial_p_value(self) -> None:
        pmf = [comb(10, k) * 0.2 ** k * 0.8 ** (10 - k) for k in range(11)]
        for k in (0, 2, 6, 10):
            expected = min(1.0, sum(x for x in pmf if x <= pmf[k] * (1 + 1e-7)))
            self.assertAlmostEqual(binomial_two_sided(k, 10, 0.2), expected)


class StrategyWithoutDataTest(unittest.TestCase):
    """Strategies called with no past draw at all; the period text only picks the seed."""

    def test_random_control_is_legal_and_reproducible(self) -> None:
        for game, m in (("L", 8), ("P", 6)):
            strategy = random_strategy(game, m, 3)
            tickets = strategy((), "seed key")
            self.assertEqual(tickets, strategy((), "seed key"))
            self.assertEqual(len({x for t in tickets for x in t.main}), 6 * m)
            if game == "P":
                self.assertEqual(len({t.second for t in tickets}), m)
        for bad in (("L", 9), ("P", 7)):
            with self.assertRaises(ValueError):
                random_strategy(*bad, 3)

    def test_engine_strategy_repeats_and_lists_the_refinement_cap(self) -> None:
        settings = {"game": "P", "m": 6, "seed": 1, "conditions": SHORT,
                    "time_limit_ms": 120_000}
        strategy = EngineStrategy(settings)
        with mock.patch.object(api, "REFINE_TIME_LIMIT_S", 0.0):
            strategy((), "capped")
        self.assertEqual((strategy.refine_limited, strategy.time_limited), (["capped"], []))
        first = strategy((), "free")
        self.assertEqual(first, EngineStrategy(settings)((), "free"))
        self.assertEqual(strategy.refine_limited, ["capped"])
        self.assertEqual(sum(strategy.statuses.values()), 2)

    def test_settings_that_would_leak_or_drift_are_refused(self) -> None:
        fixed = {"game": "P", "m": 3, "seed": 11}
        for settings in ({"game": "P", "m": 1}, {**fixed, "history": []},
                         {**fixed, "previous_draw": None}):
            with self.assertRaises(ValueError):
                EngineStrategy(settings)
        with self.assertRaises(ValueError):
            EngineStrategy({**fixed, "m": 0})((), "seed key")

    def test_without_data_nothing_is_judged(self) -> None:
        for game in ("L", "P", "X"):
            with self.subTest(game=game), self.assertRaises(ValueError):
                walk_forward(game, (), random_strategy("L", 1, 1), warmup=0)


if __name__ == "__main__":
    unittest.main()

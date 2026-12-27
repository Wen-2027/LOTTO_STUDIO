"""T-83 sub-item 2: figures of the exclusion rules (ARCHITECTURE 6.7), by counting.

No draw is made up. The figures over a history are compared with a plain reading on real
data by scripts/research_check.py; here the inputs are single parameter values.
"""
from __future__ import annotations

import contextlib
import io
import math
import sys
import unittest
from math import comb
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))

import research_check  # noqa: E402

from lotto_studio.backtest import exclusion, metrics  # noqa: E402

N = {"L": 49, "P": 38}


class MetricsTests(unittest.TestCase):
    def test_a_fair_game_gives_the_baseline_for_every_number_of_exclusions(self) -> None:
        for game, n in N.items():
            for r in (1, 3, 6):
                table, base = metrics.hit_table(game, r), metrics.hit_baseline(game, r)
                for k in range(n - 5):
                    mean = math.fsum(comb(k, h) * comb(n - k, 6 - h) / comb(n, 6) * table[k, h]
                                     for h in range(min(k, 6) + 1))
                    self.assertAlmostEqual(mean / base, 1.0, places=9, msg=(game, r, k))

    def test_cells_that_cannot_happen_are_empty(self) -> None:
        for game, n in N.items():
            table = metrics.hit_table(game)
            self.assertTrue(np.isnan(table[n - 5:]).all())  # fewer than 6 numbers left
            self.assertTrue(np.isnan(table[0, 1:]).all())  # nothing left out, h = 0 only
            self.assertEqual(table[0, 0], metrics.hit_baseline(game))
            self.assertFalse(table.flags.writeable)

    def test_one_set_of_counts(self) -> None:
        one = lambda x: np.array([x])  # noqa: E731
        for hits in range(6):  # every number of drawn ones among five left out
            got = metrics.measure("L", one(hits), one(5), m=7)
            self.assertEqual((got.mistaken, got.room), (hits / 5, 1.0))
            self.assertEqual(got.hit, metrics.hit_table("L")[5, hits])
        self.assertEqual(metrics.measure("L", one(1), one(5), m=8).room, 0.0)

    def test_no_history_gives_no_figures(self) -> None:
        for game in N:
            rule = exclusion.registered(game)[0]
            mask = exclusion.excluded(game, rule, ())
            h, k = exclusion.outcome(mask, exclusion.appearances(game, ()))
            self.assertEqual(metrics.measure(game, h, k), metrics.Metrics(None, None, None))
            self.assertEqual(metrics.relaxation(game, 1, [(rule, mask)]), ({rule: None}, None))
            self.assertEqual(metrics.relaxation(game, 1, []), ({}, None))
            self.assertEqual(exclusion.never_seen(game, ()).shape, (0, N[game]))

    def test_the_real_data_check_runs_over_an_empty_history(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            good = [research_check.check(game, [[]]) for game in N]
        self.assertEqual(good, [True, True])
        self.assertNotIn("FAIL", out.getvalue())

    def test_the_detectable_effect_matches_the_design_table(self) -> None:
        table = {"L": {1: (738, 5636, 23938), 5: (152, 1207, 5171), 12: (71, 581, 2531)},
                 "P": {1: (567, 4480, 19160), 5: (121, 997, 4264), 12: (59, 503, 2219)}}
        for game, rows in table.items():
            for k, needed in rows.items():
                for theta, periods in zip((0.5, 0.8, 0.9), needed, strict=True):
                    with self.subTest(game=game, k=k, theta=theta):
                        enough = metrics.detectable(game, np.full(int(periods * 1.1), k))
                        short = metrics.detectable(game, np.full(int(periods * 0.85), k))
                        self.assertGreaterEqual(enough or 0, theta)
                        self.assertLess(short or 0, theta)

    def test_periods_that_leave_nothing_out_show_nothing(self) -> None:
        self.assertIsNone(metrics.detectable("L", np.zeros(5000, dtype=int)))
        self.assertIsNone(metrics.detectable("P", np.array([], dtype=int)))
        for bad in (np.array([50]), np.array([-1]), np.array([1.5])):
            with self.assertRaises(ValueError):
                metrics.detectable("L", bad)

    def test_counts_that_cannot_be_are_refused(self) -> None:
        one = lambda x: np.array([x])  # noqa: E731
        for h, k, m in ((1, 0, 1), (7, 9, 1), (-1, 3, 1), (0, 50, 1), (0, 48, 1), (0.5, 3, 1),
                        (0, 3, 0)):
            with self.assertRaises(ValueError, msg=(h, k, m)):
                metrics.measure("L", one(h), one(k), m=m)
        with self.assertRaises(ValueError):
            metrics.hit_table("L", 7)


if __name__ == "__main__":
    unittest.main()

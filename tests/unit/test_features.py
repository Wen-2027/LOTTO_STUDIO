"""T-83 sub-item 4: S07 and S09 figures (ARCHITECTURE 6.8), checked by counting everything.

No draw is made up; what reads a history is compared on real data by research_check.py.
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
from lotto_studio.backtest import features  # noqa: E402
from lotto_studio.engine.combos import iter_blocks  # noqa: E402
from lotto_studio.engine.filters import mask_of  # noqa: E402

N = {"L": 49, "P": 38}


class FeatureTests(unittest.TestCase):
    def test_tail_law_matches_a_count_of_every_ticket(self) -> None:
        for game, n in N.items():
            groups = [mask_of(np.array([x for x in range(1, n + 1) if x % 10 == d]))
                      for d in range(10)]
            counted = np.zeros(49, dtype=np.int64)
            for _, tickets in iter_blocks(n):
                per = np.stack([np.bitwise_count(tickets & g) for g in groups])
                counted += np.bincount((per > 0).sum(axis=0) * 7 + per.max(axis=0),
                                       minlength=49)
            np.testing.assert_array_equal(features.tail_law(game).ravel(), counted)
            self.assertEqual(int(features.tail_law(game).sum()), comb(n, 6))

    def test_expected_different_tails_is_the_sum_of_the_digit_chances(self) -> None:
        for game, n in N.items():
            law = features.tail_law(game)
            mean = float((law.sum(axis=1) * np.arange(7)).sum()) / comb(n, 6)
            self.assertAlmostEqual(mean, math.fsum(features.tail_chances(game)), places=12)

    def test_digit_group_sizes_of_the_design(self) -> None:
        self.assertEqual(features.tail_sizes("L"), (4, 5, 5, 5, 5, 5, 5, 5, 5, 5))
        self.assertEqual(features.tail_sizes("P"), (3, 4, 4, 4, 4, 4, 4, 4, 4, 3))

    def test_theoretical_gap(self) -> None:
        for game, n in N.items():
            p = 6 / n
            self.assertAlmostEqual(features.mean_gap(game), (1 - p) / p, places=12)
            total = math.fsum(i * p * (1 - p) ** i for i in range(2000))
            self.assertAlmostEqual(total, features.mean_gap(game), places=9)

    def test_gap_bands_add_up_and_the_long_run_sum_is_n_minus_six(self) -> None:
        for game, n in N.items():
            chances = features.band_chances(game)
            self.assertEqual(len(chances), len(features.GAP_BANDS))
            self.assertAlmostEqual(math.fsum(chances), 1.0, places=12)
            self.assertAlmostEqual(6 * features.mean_gap(game), n - 6, places=12)
        np.testing.assert_array_equal(
            features.band_of(np.array([0, 4, 5, 9, 10, 19, 20, 500])), [0, 0, 1, 1, 2, 2, 3, 3])

    def test_tickets_typed_by_hand(self) -> None:
        self.assertEqual(features.tail_counts("L", [1, 11, 21, 2, 12, 40]),
                         (1, 3, 2, 0, 0, 0, 0, 0, 0, 0))
        self.assertEqual(features.shared_tails("L", [1, 11, 21, 2, 12, 40], [31, 3, 10]), 2)
        for bad in ([0], [50], [1, 1], [1.5]):
            with self.assertRaises(ValueError):
                features.tail_counts("L", bad)

    def test_no_history_gives_nothing(self) -> None:
        for game in N:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(research_check.check_features(game, []))
            self.assertEqual(features.gap_summary(game, ()), {})
            self.assertEqual(features.tail_gaps(game, ()), ())
            self.assertIsNone(features.ticket_gaps(game, (), [1, 2, 3, 4, 5, 6]))
            self.assertEqual(features.gap_totals(game, ()), features.GapTotals(0, None, None))
        with self.assertRaises(ValueError):
            features.ticket_gaps("L", (), [1, 2, 3])


if __name__ == "__main__":
    unittest.main()

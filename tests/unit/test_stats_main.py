"""First-zone statistics, on abstract test input only."""
from __future__ import annotations

import json
import math
import unittest

import numpy as np

from test_engine_support import abstract_history

from lotto_studio.domain import Draw, parse_request
from lotto_studio.stats import chi2_sf, main_statistics, uniformity

# hand-made abstract number sets, not draw results
ROWS = ((1, 2, 3, 14, 25, 46), (2, 11, 13, 15, 17, 19), (1, 2, 30, 31, 32, 49))


def draws(rows: tuple = ROWS) -> list[Draw]:
    return [Draw(f"ABSTRACT-{i}", f"1900-01-{i + 1:02d}", row, None) for i, row in enumerate(rows)]


class MainStatisticsTest(unittest.TestCase):
    def test_hand_made_input(self) -> None:
        s = main_statistics(draws(), "L")
        self.assertIsNone(s.error)
        self.assertEqual((s.periods, s.first_period, s.last_period, s.last_date),
                         (3, "ABSTRACT-0", "ABSTRACT-2", "1900-01-03"))
        self.assertEqual((s.frequency[2], s.frequency[1], s.frequency[4]), (3, 2, 0))
        self.assertEqual((s.gaps[2], s.gaps[11], s.gaps[3], s.gaps[4]), (0, 1, 2, None))
        self.assertEqual(len(s.never_seen), 49 - sum(c > 0 for c in s.frequency.values()))
        self.assertEqual(s.odd_counts, [0, 0, 0, 2, 0, 1, 0])   # 3, 5 and 3 odd numbers
        self.assertEqual(s.sums, {sum(row): 1 for row in ROWS})
        self.assertEqual(s.sum_mean, sum(map(sum, ROWS)) / 3)
        self.assertEqual(s.longest_runs, [1, 0, 2, 0, 0, 0])    # runs of 3, 1, 3
        self.assertEqual(s.zone_numbers, [6, 6, 2, 2, 2])
        self.assertEqual(s.zones_used, [0, 1, 0, 2, 0])
        self.assertEqual(s.zone_peaks, [0, 1, 1, 0, 1, 0])
        self.assertEqual((s.cooccurrence[0][1], s.cooccurrence[1][0], s.cooccurrence[1][1]), (2, 2, 0))
        self.assertEqual(sum(map(sum, s.cooccurrence)), 3 * 30)
        self.assertTrue(s.uniformity.low_expected and s.messages)
        json.dumps(s.to_dict())

    def test_bad_input_and_no_data(self) -> None:
        self.assertEqual(main_statistics(draws(), "X").error.value, "INVALID_REQUEST")
        self.assertEqual(main_statistics(draws(), "P").error.value, "INVALID_REQUEST")  # 46 > 38
        self.assertEqual(main_statistics([(1, 2, 3, 4, 5, 6)], "L").error.value, "INVALID_REQUEST")
        self.assertEqual(main_statistics([], "L").error.value, "DATA_UNAVAILABLE")

    def test_parsed_history_is_accepted(self) -> None:
        history = parse_request({"game": "P", "m": 1, "history": abstract_history(50)}).history
        s = main_statistics(history, "P")
        self.assertEqual((s.periods, sum(s.frequency.values()), len(s.cooccurrence)), (50, 300, 38))


class UniformityTest(unittest.TestCase):
    def test_statistic_and_correction(self) -> None:
        counts = [7] * 24 + [5] * 24 + [6]           # 49 numbers, 49 draws: 6 expected each
        u = uniformity(counts, 49)
        self.assertEqual((u.expected, u.df), (6.0, 48))
        self.assertAlmostEqual(u.q, 48 / 6)
        self.assertAlmostEqual(u.q_star, u.q * 48 / 43)
        with self.assertRaises(ValueError):
            uniformity([1] * 49, 2)

    def test_chi2_tail(self) -> None:
        for x, df in ((3.841458820694124, 1), (5.991464547107979, 2), (52.19231973, 37),
                      (65.17076890, 48)):                      # 5% critical values
            self.assertAlmostEqual(chi2_sf(x, df), 0.05, places=7)
        self.assertAlmostEqual(chi2_sf(7.0, 2), math.exp(-3.5))
        self.assertEqual(chi2_sf(0.0, 5), 1.0)
        self.assertLess(chi2_sf(2000.0, 48), 1e-12)

    def test_corrected_statistic_has_the_chi_square_mean(self) -> None:
        rng = np.random.default_rng(1)
        q, q_star = [], []
        for _ in range(400):   # abstract random six-number sets
            rows = rng.permuted(np.tile(np.arange(49), (200, 1)), axis=1)[:, :6]
            u = uniformity(np.bincount(rows.ravel(), minlength=49), 200)
            q.append(u.q)
            q_star.append(u.q_star)
        self.assertAlmostEqual(np.mean(q_star), 48, delta=1.5)
        self.assertAlmostEqual(np.mean(q), 43, delta=1.5)


if __name__ == "__main__":
    unittest.main()

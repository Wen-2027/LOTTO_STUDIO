"""First-zone statistics: empty data, refused input and the chi-square arithmetic.

No draw record is built (D-086); the counts below are bare totals, not draws.
"""
from __future__ import annotations

import math
import unittest

import test_engine_support  # noqa: F401  (puts src/ on the path)

from lotto_studio.stats import chi2_sf, main_statistics, uniformity


class MainStatisticsTest(unittest.TestCase):
    def test_bad_input_and_no_data(self) -> None:
        self.assertEqual(main_statistics([], "X").error.value, "INVALID_REQUEST")
        self.assertEqual(main_statistics(None, "L").error.value, "INVALID_REQUEST")
        self.assertEqual(main_statistics([None], "L").error.value, "INVALID_REQUEST")
        for game in ("L", "P"):
            empty = main_statistics([], game)
            self.assertEqual((empty.error.value, empty.periods, empty.messages),
                             ("DATA_UNAVAILABLE", 0, ["no draws"]))
            self.assertFalse(empty.frequency)


class UniformityTest(unittest.TestCase):
    def test_statistic_and_correction(self) -> None:
        counts = [7] * 24 + [5] * 24 + [6]           # 49 numbers, 49 periods: 6 expected each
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


if __name__ == "__main__":
    unittest.main()

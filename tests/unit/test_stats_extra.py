"""Special / second-zone statistics: defaults, empty data and refused input (no draw record)."""
from __future__ import annotations

import unittest

import test_engine_support  # noqa: F401  (puts src/ on the path)

from lotto_studio.stats import DEFAULT_EXTRA_PARAMS, extra_statistics


class ExtraStatisticsTest(unittest.TestCase):
    def test_defaults(self) -> None:
        self.assertEqual(vars(DEFAULT_EXTRA_PARAMS["L"]),
                         {"W": 50, "hot_n": 9, "cold_n": 14, "theta": 10, "r": 2})
        self.assertEqual(vars(DEFAULT_EXTRA_PARAMS["P"]),
                         {"W": 50, "hot_n": 2, "cold_n": 3, "theta": 10, "r": 1})

    def test_nothing_recorded_is_never_filled_in(self) -> None:
        for game in ("L", "P"):
            out = extra_statistics((), game)
            self.assertEqual(out.error.value, "DATA_UNAVAILABLE")
            self.assertEqual((out.frequency, out.gaps, out.hot, out.neighbour_rate),
                             ({}, {}, None, None))
            self.assertEqual(out.missing_periods, 0)

    def test_bad_input_is_reported_not_raised(self) -> None:
        bad = [
            ((), "X", None), ((), None, None), ((), ["P"], None),
            ((), "P", []), ((), "P", {"h": 1}), ((), "P", {"W": 5}),
            ((), "P", {"W": True}), ((), "P", {"hot_n": 8}),
            ((), "P", {"hot_n": 5, "cold_n": 4}), ((), "P", {"theta": 0}),
            ((), "P", {"r": 6}), (None, "P", None), ([None], "P", None),
        ]
        for index, (data, game, params) in enumerate(bad):
            with self.subTest(index=index):
                out = extra_statistics(data, game, params)
                self.assertEqual(out.error.value, "INVALID_REQUEST")
                self.assertTrue(out.messages)


if __name__ == "__main__":
    unittest.main()

"""Special / second-zone number statistics, on abstract test input only."""
from __future__ import annotations

import json
import unittest

from test_engine_support import abstract_history

from lotto_studio.domain import Draw, parse_request
from lotto_studio.stats import DEFAULT_EXTRA_PARAMS, extra_statistics

# hand-made abstract values, not draw results; None = value not recorded
VALUES = [1, 2, 2, None, 5, 6, 6, 1, 2, 4]


def draws(values: list, game: str = "P") -> tuple[Draw, ...]:
    rows = abstract_history(len(values))
    for row, value in zip(rows, values):
        row["extra"] = value
        if game == "L":
            row["main"] = [10, 11, 12, 13, 14, 15]
    return parse_request({"game": game, "m": 1, "history": rows}).history


class ExtraStatisticsTest(unittest.TestCase):
    def test_defaults(self) -> None:
        self.assertEqual(vars(DEFAULT_EXTRA_PARAMS["L"]),
                         {"W": 50, "hot_n": 9, "cold_n": 14, "theta": 10, "r": 2})
        self.assertEqual(vars(DEFAULT_EXTRA_PARAMS["P"]),
                         {"W": 50, "hot_n": 2, "cold_n": 3, "theta": 10, "r": 1})

    def test_window_counts_gaps_and_rates(self) -> None:
        out = extra_statistics(draws(VALUES), "P", {"W": 10, "theta": 5})
        self.assertIsNone(out.error)
        self.assertEqual((out.window_periods, out.sample_periods, out.missing_periods), (10, 9, 1))
        self.assertEqual((out.history_periods, out.history_missing), (10, 1))
        self.assertEqual((out.first_period, out.last_period), ("ABSTRACT-00000", "ABSTRACT-00009"))
        self.assertEqual((out.first_date, out.last_date), ("1900-01-01", "1900-01-10"))
        self.assertEqual(out.frequency, {1: 2, 2: 3, 3: 0, 4: 1, 5: 1, 6: 2, 7: 0, 8: 0})
        # the unrecorded period still counts as one period of absence
        self.assertEqual(out.gaps, {1: 2, 2: 1, 3: None, 4: 0, 5: 5, 6: 3, 7: None, 8: None})
        self.assertEqual(out.never_seen, [3, 7, 8])
        self.assertEqual(out.overdue, [3, 5, 7, 8])
        self.assertEqual(out.hot, [2, 1])          # count, then most recent
        self.assertEqual(out.cold, [3, 7, 8])
        self.assertFalse(set(out.hot) & set(out.cold))
        # 9 adjacent pairs, 2 touch the unrecorded period
        self.assertEqual((out.pair_count, out.neighbour_hits, out.repeat_hits), (7, 3, 2))
        self.assertEqual((out.neighbour_rate, out.repeat_rate), (3 / 7, 2 / 7))
        json.dumps(out.to_dict(), allow_nan=False)

    def test_short_window_and_full_history(self) -> None:
        recent = extra_statistics(draws(VALUES * 2), "P", {"W": 10})
        full = extra_statistics(draws(VALUES * 2), "P", {"W": 0})
        self.assertEqual((recent.window_periods, full.window_periods), (10, 20))
        self.assertEqual((recent.sample_periods, full.sample_periods), (9, 18))
        self.assertIsNotNone(full.hot)

    def test_hot_cold_need_enough_history(self) -> None:
        for params, have in (({"W": 50}, 10), ({"W": 0}, 19)):
            out = extra_statistics(draws((VALUES * 2)[:have]), "P", params)
            self.assertEqual((out.error, out.hot, out.cold), (None, None, None))
            self.assertIn("hot/cold: needs", out.messages[0])
            self.assertEqual(out.window_periods, have)

    def test_nothing_recorded_is_never_filled_in(self) -> None:
        for values in ([None] * 30, []):
            out = extra_statistics(draws(values) if values else (), "P")
            self.assertEqual(out.error.value, "DATA_UNAVAILABLE")
            self.assertEqual((out.frequency, out.gaps, out.hot, out.neighbour_rate),
                             ({}, {}, None, None))
            self.assertEqual(out.missing_periods, len(values))

    def test_lotto_special_number_ignores_main_numbers(self) -> None:
        out = extra_statistics(draws([1, 49, 3, 5] * 13, "L"), "L")
        self.assertEqual(len(out.frequency), 49)
        self.assertEqual(out.frequency[10], 0)
        self.assertEqual((len(out.hot), len(out.cold)), (9, 14))
        self.assertEqual(out.hot[:4], [5, 3, 49, 1])
        # window = last 50 of 1,49,3,5 repeating: only the pair (3, 5) is within r=2
        self.assertEqual((out.pair_count, out.repeat_hits), (49, 0))
        self.assertEqual(out.neighbour_hits, 13)

    def test_bad_input_is_reported_not_raised(self) -> None:
        history = draws(VALUES)
        bad = [
            (history, "X", None), (history, None, None), (history, ["P"], None),
            (history, "P", []), (history, "P", {"h": 1}), (history, "P", {"W": 5}),
            (history, "P", {"W": True}), (history, "P", {"hot_n": 8}),
            (history, "P", {"hot_n": 5, "cold_n": 4}), (history, "P", {"theta": 0}),
            (history, "P", {"r": 6}), (None, "P", None), ([{"extra": 1}], "P", None),
            (draws([40] * 3, "L"), "P", None),
        ]
        for index, (data, game, params) in enumerate(bad):
            with self.subTest(index=index):
                out = extra_statistics(data, game, params)
                self.assertEqual(out.error.value, "INVALID_REQUEST")
                self.assertTrue(out.messages)


if __name__ == "__main__":
    unittest.main()

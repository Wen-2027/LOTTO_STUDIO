"""L-A00 8121516002: an older draw is never passed off as the previous one.
Dates and request keys only; no draw is made up (D-089)."""
from __future__ import annotations

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.domain.models import RequestError, parse_request  # noqa: E402
from lotto_studio.ui.panel import previous_basis  # noqa: E402


class PreviousBasisTest(unittest.TestCase):
    def test_the_newest_daily_draw_stands_when_nothing_later_is_due(self) -> None:
        self.assertEqual(previous_basis("2026-01-02", "2026-01-30", ()), "daily")
        # draws missing between the history and the daily one do not matter for it
        self.assertEqual(previous_basis("2026-01-02", "2026-01-30", ("2026-01-06",)), "daily")

    def test_no_older_draw_is_passed_off(self) -> None:
        self.assertEqual(previous_basis("2026-01-02", None, ("2026-01-06",)), "none")
        self.assertEqual(previous_basis("2026-01-02", "2026-01-09", ("2026-01-13",)), "none")

    def test_the_end_of_the_history_stands_when_nothing_is_missing(self) -> None:
        self.assertEqual(previous_basis("2026-01-02", None, ()), "history")


class PreviousFromTest(unittest.TestCase):
    def test_only_the_two_stated_forms_are_accepted(self) -> None:
        for value, previous in (("daily", None), ("other", None), (["none"], None)):
            with self.subTest(value=value), self.assertRaises(RequestError):
                parse_request({"game": "L", "m": 1, "previous_draw": previous,
                               "previous_from": value})

    def test_stating_none_leaves_no_previous_draw(self) -> None:
        request = parse_request({"game": "L", "m": 1, "previous_from": "none"})
        self.assertEqual((request.previous_main, request.previous_source), (None, None))


if __name__ == "__main__":
    unittest.main()

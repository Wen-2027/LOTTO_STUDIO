"""Hit counting. All numbers here are abstract test input, not draws."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.ui.prize import draw_problem, match  # noqa: E402

DRAW = [1, 2, 3, 4, 5, 6]


def ticket(main: list[int], second: int | None = None) -> dict:
    return {"main": main, "second": second}


class PrizeTest(unittest.TestCase):
    def test_lotto_counts_hits_and_special(self) -> None:
        records = [ticket(DRAW), ticket([1, 2, 7, 8, 9, 10]), ticket([11, 12, 13, 14, 15, 16])]
        self.assertEqual(match("L", records, DRAW, 7), ([6, 2, 0], [False, True, False]))

    def test_power_counts_hits_and_second_zone(self) -> None:
        records = [ticket(DRAW, 8), ticket([8, 9, 10, 11, 12, 13], 1)]
        # second zone 8 is independent of first-zone number 8
        self.assertEqual(match("P", records, DRAW, 8), ([6, 0], [True, False]))

    def test_no_records(self) -> None:
        self.assertEqual(match("P", [], DRAW, 1), ([], []))

    def test_incomplete_or_illegal_draw_is_refused(self) -> None:
        for game, main, extra in (("L", DRAW[:5], 7), ("L", DRAW, None), ("L", DRAW, 6),
                                  ("L", DRAW, 50), ("L", [1, 1, 2, 3, 4, 5], 7),
                                  ("P", [1, 2, 3, 4, 5, 39], 1), ("P", DRAW, 9)):
            with self.subTest(game=game, main=main, extra=extra):
                self.assertIsNotNone(draw_problem(game, main, extra))
                with self.assertRaises(ValueError):
                    match(game, [], main, extra)
        self.assertIsNone(draw_problem("P", DRAW, 6))


if __name__ == "__main__":
    unittest.main()

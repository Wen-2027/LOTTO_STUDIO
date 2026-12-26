"""Prize check: empty input, and the shipped rule tables read by their own period bounds (D-089).

No draw, period id or date is typed here: periods come from TABLES. Hit counts run over their
whole range. Checks of typed or future periods are preserved, not run.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.domain.prizes import TABLES, grade, tier_name  # noqa: E402
from lotto_studio.ui.prize import (NOT_WON, draw_problem, match, read_period,  # noqa: E402
                                   rule_notes, tier_labels, unverified_reason)


class PrizeTest(unittest.TestCase):
    def test_an_empty_draw_is_refused(self) -> None:
        for game in ("L", "P"):
            with self.subTest(game=game):
                self.assertIsNotNone(draw_problem(game, [], None))
                with self.assertRaises(ValueError):
                    match(game, [], [], None)


class TierTest(unittest.TestCase):
    def test_period_format(self) -> None:
        """The empty entry only; malformed text is not made up."""
        self.assertEqual(read_period(""), (None, None))
        self.assertEqual(read_period("   "), (None, None))

    def test_labels_cover_every_hit_count_of_every_table(self) -> None:
        cells = [(hits, bonus) for hits in range(7) for bonus in (False, True)]
        hits, bonus = [h for h, _ in cells], [b for _, b in cells]
        for table in TABLES:
            for period in filter(None, (table.first_period, table.last_period)):
                with self.subTest(game=table.game, period=period):
                    self.assertIsNone(unverified_reason(table.game, period))
                    self.assertEqual(
                        tier_labels(table.game, period, hits, bonus),
                        [tier_name(table.game, period, int(grade(table.game, period, h, b)))
                         or NOT_WON for h, b in cells])

    def test_no_period_and_no_tickets(self) -> None:
        for table in TABLES:
            self.assertEqual(tier_labels(table.game, table.first_period, [], []), [])
        for game in ("L", "P"):
            self.assertIn("未輸入", unverified_reason(game, ""))
            self.assertEqual(rule_notes(game, []), "")


if __name__ == "__main__":
    unittest.main()

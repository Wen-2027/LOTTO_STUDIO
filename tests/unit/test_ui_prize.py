"""Prize check: empty input, and the shipped rule tables read by their own period bounds (D-089).

No draw, period id or date is typed here: periods come from TABLES. Hit counts run over their
whole range. Checks of typed or future periods are preserved, not run.
"""
from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.domain.prizes import TABLES, grade, tier_name  # noqa: E402
from lotto_studio.ui.prize import (NOT_WON, PRESUMED_STARTS, draw_problem, match,  # noqa: E402
                                   presumed_note, read_period, rule_notes, tier_labels,
                                   unverified_reason)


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


class PresumedStartTest(unittest.TestCase):
    """T-250 (SPEC 4.2): the starts no document states are said to be presumed."""

    def test_every_first_sequence_start_of_a_table_is_marked_and_no_other(self) -> None:
        self.assertEqual(set(PRESUMED_STARTS), {(t.game, t.first_period) for t in TABLES
                                                if t.first_period.endswith("000001")})

    def test_the_note_names_the_presumed_starts_of_the_tables_shown(self) -> None:
        for table in TABLES:
            note = presumed_note(table.game, [table.first_period, table.first_period])
            if (table.game, table.first_period) in PRESUMED_STARTS:
                self.assertTrue(note.startswith("起始期別屬推定："), note)
                self.assertEqual(note.count(table.first_period), 1, note)
            else:
                self.assertEqual(note, "")
        for game in ("L", "P"):
            self.assertEqual(presumed_note(game, []), "")
            self.assertIn("沒有施行日條款", presumed_note(game, ["113000001"]))

    def test_each_place_that_names_a_table_adds_the_note(self) -> None:
        """Static: most of these captions need typed or real draws to appear."""
        root = Path(__file__).resolve().parents[2] / "src/lotto_studio/ui"
        for file, function in (("prize.py", "unverified_reason"), ("prize_view.py", "_tier_note"),
                               ("batch_view.py", "_tiers"), ("bought_view.py", "_game"),
                               ("backtest_view.py", "_show"), ("union_view.py", "render")):
            with self.subTest(file=file):
                tree = ast.parse((root / file).read_text("utf-8"))
                body = next(n for n in tree.body
                            if isinstance(n, ast.FunctionDef) and n.name == function)
                self.assertIn("presumed_note(game" if file != "batch_view.py"
                              else "presumed_note(result.game", ast.unparse(body))


if __name__ == "__main__":
    unittest.main()

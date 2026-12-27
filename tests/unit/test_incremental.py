"""T-83: the incremental state (ARCHITECTURE 6.9). No draw is made up.

That extending equals recomputing everything is checked period by period on real data by
scripts/research_check.py; here the look-back bound it rests on, and the empty history.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.backtest import exclusion, incremental, metrics  # noqa: E402


class IncrementalTests(unittest.TestCase):
    def test_no_rule_looks_further_back_than_the_window(self) -> None:
        for game in ("L", "P"):
            for rule in exclusion.registered(game):
                if rule.code == "X06":
                    self.assertLessEqual(exclusion.tail_gap(game, rule.args[0]), incremental.WINDOW)
                elif rule.code in ("X01", "X02", "X05", "X07"):
                    self.assertLessEqual(rule.args[0], incremental.WINDOW, rule)
                if rule.code == "X05":
                    self.assertLessEqual(rule.args[1], 6)
        self.assertLessEqual(max(exclusion.X10_WINDOWS), incremental.WINDOW)
        self.assertLessEqual(exclusion.X10_TOP, 6)

    def test_an_empty_history(self) -> None:
        for game, n in (("L", 49), ("P", 38)):
            state = incremental.update(None, game, ())
            rules = len(exclusion.registered(game))
            self.assertEqual(state.masks.shape, (rules, 0, n))
            state = incremental.with_relaxation(state, 5)
            self.assertEqual(state.dropped[5].shape, (rules, 0))
            self.assertIs(incremental.with_relaxation(state, 5), state)
            self.assertIs(incremental.update(state, game, ()), state)
            shares, any_share = metrics.relaxation_shares(
                exclusion.registered(game), state.masks, state.dropped[5])
            self.assertEqual((set(shares.values()), any_share), ({None}, None))

    def test_another_game_starts_over(self) -> None:
        state = incremental.update(None, "L", ())
        self.assertEqual(incremental.update(state, "P", ()).masks.shape[2], 38)


if __name__ == "__main__":
    unittest.main()

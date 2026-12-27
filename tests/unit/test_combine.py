"""T-83 sub-item 1: combining rules and counting several tickets (ARCHITECTURE 6.8).

The number sets below are parameters chosen here (what a rule would leave out, what a
person would type as a ticket); none stands for a draw.
"""
from __future__ import annotations

import sys
import unittest
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.backtest.combine import combine, union_share  # noqa: E402
from lotto_studio.backtest.exclusion import Rule, registered  # noqa: E402

N = {"L": 49, "P": 38}


class CombineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.rules = registered("L")
        self.first, self.middle, self.last = self.rules[0], self.rules[10], self.rules[-1]

    def test_everything_applies_while_there_is_room(self) -> None:
        got = combine("L", 2, [(self.first, range(1, 11)), (self.last, range(5, 15))], {49})
        self.assertEqual((len(got.excluded), got.relaxed, got.feasible), (15, (), True))

    def test_the_latest_registered_rule_goes_first(self) -> None:
        got = combine("L", 5, [(self.first, range(1, 11)), (self.last, range(11, 31))])
        self.assertEqual((got.applied, got.relaxed), ((self.first,), (self.last,)))
        self.assertEqual(got.excluded, frozenset(range(1, 11)))

    def test_a_rule_that_still_fits_is_put_back(self) -> None:
        # 6 x 5 = 30 of 49 are needed: only the middle rule has to go
        got = combine("L", 5, [(self.first, range(1, 11)), (self.middle, range(11, 31)),
                               (self.last, range(31, 39))])
        self.assertEqual(got.relaxed, (self.middle,))
        self.assertEqual(N["L"] - len(got.excluded), 31)

    def test_locked_and_hand_typed_are_never_dropped(self) -> None:
        got = combine("L", 5, [(self.first, range(1, 11)), (self.last, range(11, 31))],
                      locked={self.last})
        self.assertFalse(got.feasible)
        self.assertIn(self.last, got.applied)
        self.assertEqual(got.relaxed, (self.first,))
        hand = combine("L", 8, [(self.first, range(1, 4))], hand=range(40, 50))
        self.assertEqual((hand.feasible, hand.excluded), (False, frozenset(range(40, 50))))

    def test_without_zero_overlap_the_tickets_must_still_differ(self) -> None:
        for m, usable in ((1, 6), (2, 7), (7, 7), (8, 8)):
            rule = [(self.first, range(1, N["L"] - usable + 1))]
            got = combine("L", m, rule, disjoint=False)
            self.assertEqual((got.feasible, got.relaxed), (True, ()), (m, usable))
            short = [(self.first, range(1, N["L"] - usable + 2))]
            self.assertEqual(combine("L", m, short, disjoint=False).relaxed, (self.first,))

    def test_a_required_number_is_never_left_out_by_a_rule(self) -> None:
        got = combine("L", 2, [(self.first, range(1, 11)), (self.last, range(20, 25))],
                      locked={self.first}, include={3, 22, 40})
        self.assertEqual(got.spared, frozenset({3, 22}))
        self.assertEqual(got.excluded,
                         (frozenset(range(1, 11)) | frozenset(range(20, 25))) - {3, 22})
        with self.assertRaises(ValueError):
            combine("L", 1, [], hand={5}, include={5})

    def test_bad_input_is_refused(self) -> None:
        for call in (lambda: combine("L", 0, []), lambda: combine("L", 1, [], hand={50}),
                     lambda: combine("L", 1, [(self.first, {1}), (self.first, {2})]),
                     lambda: combine("P", 1, [(Rule("X09"), {1})]),  # 大樂透 only
                     lambda: combine("L", 1, [], locked={self.first}),
                     lambda: union_share("L", [[1, 2, 3]], 3),
                     lambda: union_share("L", [], 7)):
            with self.assertRaises(ValueError):
                call()

    def test_counts_match_the_closed_forms(self) -> None:
        for game, n in N.items():
            one = sum(comb(6, h) * comb(n - 6, 6 - h) for h in range(3, 7)) / comb(n, 6)
            first, second = list(range(1, 7)), list(range(7, 13))
            self.assertEqual(union_share(game, [first], 3), one)
            self.assertEqual(union_share(game, [first, first], 3), one)
            both = comb(6, 3) ** 2 / comb(n, 6)  # disjoint: both reach 3 only with 3 and 3
            self.assertAlmostEqual(union_share(game, [first, second], 3), 2 * one - both, 15)
            self.assertLess(union_share(game, [first, list(range(2, 8))], 3), 2 * one - both)
            self.assertEqual((union_share(game, [], 0), union_share(game, [first], 0)), (0.0, 1.0))


if __name__ == "__main__":
    unittest.main()

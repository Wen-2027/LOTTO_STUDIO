"""T-158: the incremental S13 count equals the full enumeration (ARCHITECTURE 6.6). No draw
is made up: the inputs are graphs on the numbers (which pairs are marked), a space of pure
combinatorics, and the full count is the engine's own predicate over every combination.

That the marked pairs of a real history give the same series as `condition_ratio.observe`
rests on both using the engine's pairs and predicate; it is only checked on real data by
scripts/research_check.py --slow.
"""
from __future__ import annotations

import sys
import unittest
from itertools import combinations
from math import comb
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.backtest import condition_ratio, cooccurrence, exclusion  # noqa: E402
from lotto_studio.engine.filters import _cooccurrence  # noqa: E402

N = {"L": 49, "P": 38}


def enumerated(over: np.ndarray, n: int) -> float:
    """The product's full count: every C(n,6) combination through the engine's predicate."""
    return condition_ratio._enumerated(_cooccurrence(over), n)


def graph(n: int, pairs) -> np.ndarray:
    over = np.zeros((n + 1, n + 1), dtype=bool)
    for i, j in pairs:
        over[i, j] = over[j, i] = True
    return over


class CountTests(unittest.TestCase):
    def test_every_graph_on_six_of_twelve_numbers(self) -> None:
        """All 2^15 graphs, one change at a time (Gray code), up and down."""
        n, edges = 12, list(combinations(range(1, 7), 2))
        count = cooccurrence.Count(n)
        for step in range(1, 2 ** len(edges)):
            count.flip(*edges[(step & -step).bit_length() - 1])
            self.assertEqual(count.free / comb(n, 6), enumerated(count.marked, n), step)

    def test_every_graph_on_the_way_to_the_complete_one_and_back(self) -> None:
        """At full size, against closed forms after every number."""
        for n in N.values():
            count = cooccurrence.Count(n)
            for v in range(1, n + 1):
                for w in range(v + 1, n + 1):
                    count.flip(v, w)
                # 1..v are partners of everything: a free set holds none of them
                self.assertEqual(count.free, comb(n - v, 6), (n, v))
            self.assertEqual(count.free, 0)
            for w in range(n, 0, -1):  # another order on the way back
                for v in range(1, w):
                    count.flip(v, w)
                # a clique on 1..w-1 is left: at most one of them
                self.assertEqual(count.free, comb(n - w + 1, 6)
                                 + (w - 1) * comb(n - w + 1, 5), (n, w))
            self.assertEqual(count.free, comb(n, 6))

    def test_equals_the_full_enumeration_at_full_size(self) -> None:
        for n in N.values():
            path = [(x, x + 1) for x in range(1, n)]
            count = cooccurrence.Count(n)
            self.assertEqual(count.move_to(graph(n, path)), comb(n - 5, 6))  # no neighbours
            self.assertEqual(count.free / comb(n, 6), enumerated(graph(n, path), n))
            mixed = graph(n, path[::2] + [(i, j) for i, j in combinations(range(1, n + 1), 2)
                                          if (i + j) % 11 == 0])
            fresh = cooccurrence.Count(n)
            self.assertEqual(count.move_to(mixed), fresh.move_to(mixed))  # any way there
            self.assertEqual(count.free / comb(n, 6), enumerated(mixed, n))

    def test_the_diagonal_is_not_a_pair(self) -> None:
        count = cooccurrence.Count(N["P"])
        self.assertEqual(count.move_to(np.eye(N["P"] + 1, dtype=bool)), comb(N["P"], 6))

    def test_no_history_rates_nothing_the_same_way(self) -> None:
        for game in N:
            got = cooccurrence.observe(game, ())
            want = condition_ratio.observe(game, (), ("S13",))["S13"]
            self.assertEqual((got.passed.tolist(), got.share.tolist()),
                             (want.passed.tolist(), want.share.tolist()))
            found = condition_ratio.assess(game, "S13", [got])
            self.assertEqual((found.triggers, found.rating), (0, exclusion.TOO_FEW))


if __name__ == "__main__":
    unittest.main()

"""Properties: enumeration, predicate agreement, invariants, reproducibility, weighting."""
from __future__ import annotations

import random
import time
import unittest
from itertools import combinations
from math import comb

import numpy as np

from test_engine_support import ABSTRACT_PREVIOUS, abstract_history, only

from lotto_studio.domain import parse_request
from lotto_studio.engine import generate, verify_tickets
from lotto_studio.engine.combos import from_mask, iter_chunks, to_masks
from lotto_studio.engine.context import build_context
from lotto_studio.engine.filters import build_predicate
from lotto_studio.engine.sampler import Search
from lotto_studio.engine.verify import _passes


class EnumerationTest(unittest.TestCase):
    def test_small_pool_matches_itertools(self) -> None:
        rows = [tuple(r) for chunk in iter_chunks(13, chunk_rows=100) for r in chunk.tolist()]
        self.assertEqual(rows, list(combinations(range(1, 14), 6)))

    def test_p_space_is_complete_and_ordered(self) -> None:
        masks = np.concatenate([to_masks(c) for c in iter_chunks(38)])
        self.assertEqual(len(masks), comb(38, 6))
        self.assertEqual(len(np.unique(masks)), comb(38, 6))
        self.assertEqual(from_mask(int(masks[-1])), (33, 34, 35, 36, 37, 38))


class PredicateAgreementTest(unittest.TestCase):
    """Vectorised filters must agree with the independent verifier."""

    def test_random_parameters(self) -> None:
        rng = random.Random(20261224)
        for game, n in (("L", 49), ("P", 38)):
            sample = [sorted(rng.sample(range(1, n + 1), 6)) for _ in range(1500)]
            sample += [list(range(s, s + 6)) for s in (1, 7, n - 5)]
            sample += [[1, 2, 3, 4, 5, n], [1, 11, 21, 31, 2, 12], [5, 10, 15, 20, 25, 30]]
            chunk = np.array([sorted(row) for row in sample], dtype=np.int16)
            for round_ in range(4):
                lo, hi = sorted((rng.randint(0, 6), rng.randint(0, 6)))
                params = {
                    "S02": {"range": [lo, hi]},
                    "S03": {"range": [80 + 10 * round_, 160]},
                    "S04": {"c": 1 + round_},
                    "S05": {"tau": rng.randint(1, n - 1), "range": [lo, hi]},
                    "S06": {"W": 20 + round_, "h": 1 + 4 * round_,
                            "hot_range": [0, 1 + round_], "cold_range": [0, 2]},
                    "S07": {"theta": 1 + 3 * round_, "range": [lo, hi]},
                    "S08": {"range": [round_, 6 + round_]},
                    "S09": {"M": 1 + round_},
                    "S10": {"u": 2 + round_, "v": 1 + round_},
                    "S11": {"range": [10 + 5 * round_, n - 1 - round_]},
                    "S12": {"p": 1 + round_, "q": 10 + 5 * round_},
                    "S13": {"W": 50 + 10 * round_, "cmax": 1 + round_},
                    "S14": {"range": [0, round_]},
                }
                request = parse_request({
                    "game": game, "m": 1, "conditions": only(**params),
                    "history": abstract_history(90, n)})
                ctx = build_context(request)
                for cid in params:
                    condition = request.conditions[cid]
                    fast = build_predicate(cid, condition, ctx)(chunk)
                    slow = [_passes(cid, condition.params, tuple(r), request)
                            for r in chunk.tolist()]
                    with self.subTest(game=game, round=round_, cid=cid):
                        self.assertEqual(fast.tolist(), slow)

    def test_default_feasible_counts_match_spec(self) -> None:
        for game, expected in (("L", 8_306_282), ("P", 1_318_059)):
            response = generate({"game": game, "m": 1, "seed": 1,
                                 "previous_draw": ABSTRACT_PREVIOUS})
            self.assertEqual(response.diagnostics.feasible_count, expected)


class InvariantTest(unittest.TestCase):
    def assert_valid(self, payload: dict) -> None:
        response = generate(payload)
        self.assertEqual(response.status.value, "FEASIBLE", response.diagnostics.messages)
        request = parse_request(payload)
        self.assertEqual(verify_tickets(request, response.tickets,
                                        response.applied_conditions), [])
        mains = [t.main for t in response.tickets]
        self.assertEqual(len(mains), request.m)
        for main in mains:
            self.assertEqual((len(main), len(set(main))), (6, 6))
            self.assertTrue(all(1 <= x <= request.game.n for x in main))
        flat = [x for main in mains for x in main]
        if request.h4_disjoint:
            self.assertEqual(len(flat), len(set(flat)))
        else:
            self.assertEqual(len(mains), len(set(mains)))
        seconds = [t.second for t in response.tickets]
        if request.game.code == "P":
            self.assertTrue(all(1 <= b <= 8 for b in seconds))
            if request.h6_second_disjoint:
                self.assertEqual(len(seconds), len(set(seconds)))
        else:
            self.assertEqual(seconds, [None] * request.m)

    def test_full_disjoint_sets_over_seeds(self) -> None:
        for seed in range(8):
            with self.subTest(seed=seed):
                self.assert_valid({"game": "P", "m": 6, "seed": seed,
                                   "previous_draw": ABSTRACT_PREVIOUS})
        self.assert_valid({"game": "L", "m": 8, "seed": 3, "previous_draw": ABSTRACT_PREVIOUS})

    def test_without_disjoint_constraints(self) -> None:
        self.assert_valid({"game": "P", "m": 50, "seed": 5, "h4_disjoint": False,
                           "h6_second_disjoint": False, "previous_draw": ABSTRACT_PREVIOUS})

    def test_all_conditions_with_abstract_history(self) -> None:
        conditions = {f"S{i:02d}": {"enabled": True} for i in range(1, 15)}
        conditions["S13"]["params"] = {"W": 50, "cmax": 8}
        conditions["S14"]["params"] = {"range": [0, 3]}
        self.assert_valid({"game": "P", "m": 2, "seed": 11, "mode": "auto_relax",
                           "conditions": conditions, "history": abstract_history(120)})

    def test_h6_off_keeps_h4(self) -> None:
        self.assert_valid({"game": "P", "m": 6, "seed": 2, "h6_second_disjoint": False,
                           "previous_draw": ABSTRACT_PREVIOUS})


class ReproducibilityTest(unittest.TestCase):
    def test_same_input_same_output(self) -> None:
        payload = {"game": "P", "m": 4, "seed": 42, "previous_draw": ABSTRACT_PREVIOUS}
        first, second = generate(payload).to_dict(), generate(payload).to_dict()
        self.assertEqual(first, second)
        other = generate({**payload, "seed": 43}).to_dict()
        self.assertNotEqual(first["tickets"], other["tickets"])

    def test_sampling_is_proportional_to_weight(self) -> None:
        """P(A) = W(A) / sum W over abstract candidate masks in two weight classes."""
        full = [np.array([1, 2], np.uint64), np.empty(0, np.uint64),
                np.array([4], np.uint64)] + [np.empty(0, np.uint64)] * 4
        search = Search(m=1, disjoint=True, factor=2.0, rng=np.random.Generator(
            np.random.PCG64(7)), node_limit=10**9, deadline=time.monotonic() + 60)
        hits = {1: 0, 2: 0, 4: 0}
        draws = 24_000
        for _ in range(draws):
            hits[search.run(full)[0]] += 1  # type: ignore[index]
        for mask, weight in ((1, 1), (2, 1), (4, 4)):
            p = weight / 6
            sigma = (draws * p * (1 - p)) ** 0.5
            self.assertLess(abs(hits[mask] - draws * p), 4 * sigma)


if __name__ == "__main__":
    unittest.main()

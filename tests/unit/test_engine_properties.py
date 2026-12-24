"""Properties: enumeration, predicate agreement, invariants, reproducibility, weighting."""
from __future__ import annotations

import random
import time
import unittest
from itertools import combinations
from math import comb
from unittest import mock

import numpy as np

from test_engine_support import (ABSTRACT_PREVIOUS, abstract_history, abstract_random_history,
                                 only)

from lotto_studio.domain import CONDITION_IDS, parse_request
from lotto_studio.engine import generate, sampler, verify_tickets
from lotto_studio.engine.combos import from_mask, iter_blocks, iter_chunks, to_masks
from lotto_studio.engine.context import build_context
from lotto_studio.engine.filters import build_predicate
from lotto_studio.engine.sampler import CandidateBuilder, Search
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

    def test_block_masks_match_block_numbers(self) -> None:
        for n in (13, 38, 49):
            with self.subTest(n=n):
                for chunk, masks in iter_blocks(n, chunk_rows=500_000):
                    self.assertTrue(np.array_equal(masks, to_masks(chunk)))


class PredicateAgreementTest(unittest.TestCase):
    """Vectorised filters must agree with the independent verifier."""

    def test_random_parameters(self) -> None:
        rng = random.Random(20261224)
        for game, n in (("L", 49), ("P", 38)):
            sample = [sorted(rng.sample(range(1, n + 1), 6)) for _ in range(1500)]
            sample += [list(range(s, s + 6)) for s in (1, 7, n - 5)]
            sample += [[1, 2, 3, 4, 5, n], [1, 11, 21, 31, 2, 12], [5, 10, 15, 20, 25, 30]]
            chunk = np.array([sorted(row) for row in sample], dtype=np.int16)
            masks = to_masks(chunk)
            for round_ in range(4):
                lo, hi = sorted((rng.randint(0, 6), rng.randint(0, 6)))
                params = {
                    "S02": {"range": [lo, hi]},
                    "S03": {"range": [80 + 10 * round_, 160]},
                    "S04": {"c": 1 + round_},
                    "S05": {"tau": rng.randint(1, n - 1),
                            "big": rng.sample(range(7), 1 + round_)},
                    "S06": {"W": (20 + round_) * (round_ < 3), "hot_n": 1 + 4 * round_,
                            "cold_n": 14 - 3 * round_,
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
                    "history": abstract_random_history(90, n, seed=round_)})
                ctx = build_context(request)
                for cid in params:
                    condition = request.conditions[cid]
                    fast = build_predicate(cid, condition, ctx)(chunk, masks)
                    slow = [_passes(cid, condition.params, tuple(r), request)
                            for r in chunk.tolist()]
                    with self.subTest(game=game, round=round_, cid=cid):
                        self.assertEqual(fast.tolist(), slow)


class CacheTest(unittest.TestCase):
    """A rebuild after one changed condition equals a build from scratch."""

    def test_only_the_changed_condition_is_evaluated_again(self) -> None:
        payload = {"game": "P", "m": 1, "history": abstract_random_history(600)}
        request = parse_request(payload)
        ctx = build_context(request)
        widened = parse_request({**payload, "conditions": {
            "S05": {"params": {"big": [1, 2, 3, 4, 5]}}}}).conditions
        builder = CandidateBuilder(ctx)
        first = builder.build(request.conditions, time.monotonic() + 60)
        with mock.patch.object(sampler, "build_predicate", wraps=sampler.build_predicate) as spy:
            second = builder.build(widened, time.monotonic() + 60)
        self.assertEqual([call.args[0] for call in spy.call_args_list], ["S05"])
        fresh = CandidateBuilder(ctx).build(widened, time.monotonic() + 60)
        self.assertTrue(second.same_rows(fresh.bits))
        self.assertFalse(second.same_rows(first.bits))
        self.assertEqual(second.counts, fresh.counts)
        for a, b in zip(second.buckets, fresh.buckets):
            self.assertTrue(np.array_equal(a, b))
        with mock.patch.object(sampler, "build_predicate", wraps=sampler.build_predicate) as spy:
            again = builder.build(request.conditions, time.monotonic() + 60)
        self.assertEqual(spy.call_args_list, [])          # the earlier stage is still cached
        self.assertTrue(again.same_rows(first.bits))
        self.assertEqual(again.counts, first.counts)


class WeightTest(unittest.TestCase):
    """S01: two separate categories, no number weighted twice."""

    def build(self, **s01: float) -> tuple:
        # previous numbers 1..6 are each other's neighbours: they count once, as repeats
        request = parse_request({"game": "P", "m": 1, "previous_draw": ABSTRACT_PREVIOUS,
                                 "conditions": only(S01={"r": 1, **s01})})
        ctx = build_context(request)
        return ctx, CandidateBuilder(ctx).build(request.conditions, time.monotonic() + 60)

    def test_categories_do_not_overlap(self) -> None:
        ctx, _ = self.build()
        self.assertEqual(np.flatnonzero(ctx.neighbours).tolist(), [7])
        self.assertEqual(np.flatnonzero(ctx.previous).tolist(), [1, 2, 3, 4, 5, 6])

    def test_row_weight_is_the_product_over_both_categories(self) -> None:
        _, candidate = self.build(beta=1.0, beta_prev=3.0)
        self.assertEqual(sum(len(a) for a in candidate.buckets), comb(38, 6))
        for rows, weight in zip(candidate.buckets, candidate.weights):
            for mask in rows[:: max(1, len(rows) // 50)]:
                numbers = from_mask(int(mask))
                repeats = sum(x <= 6 for x in numbers)
                self.assertEqual(weight, 2.0 ** (7 in numbers) * 4.0 ** repeats)

    def test_defaults_leave_previous_numbers_unweighted(self) -> None:
        _, candidate = self.build()
        self.assertEqual(candidate.weights, [1.5**k for k in range(7)])
        self.assertEqual([len(a) for a in candidate.buckets[:2]],
                         [comb(37, 6), comb(37, 5)])   # without / with number 7
        _, flat = self.build(beta=0.0, beta_prev=0.0)
        self.assertEqual(flat.weights, [1.0])

    def test_sampling_is_proportional_to_weight(self) -> None:
        """P(A) = W(A) / sum W over abstract candidate masks in two weight classes."""
        full = [np.array([1, 2], np.uint64), np.array([4], np.uint64)]
        search = Search(m=1, disjoint=True, weights=[1.0, 4.0], rng=np.random.Generator(
            np.random.PCG64(7)), node_limit=10**9, deadline=time.monotonic() + 60)
        hits = {1: 0, 2: 0, 4: 0}
        draws = 24_000
        for _ in range(draws):
            hits[search.run(full)[0]] += 1  # type: ignore[index]
        for mask, weight in ((1, 1), (2, 1), (4, 4)):
            p = weight / 6
            sigma = (draws * p * (1 - p)) ** 0.5
            self.assertLess(abs(hits[mask] - draws * p), 4 * sigma)


class SizeAndHotColdTest(unittest.TestCase):
    def test_big_numbers_start_above_24_and_19(self) -> None:
        for game, tau in (("L", 24), ("P", 19)):
            for big, test in (([6], lambda x, t: x > t), ([0], lambda x, t: x <= t)):
                with self.subTest(game=game, big=big):
                    response = generate({"game": game, "m": 3, "seed": 5,
                                         "conditions": only(S05={"big": big})})
                    self.assertEqual(response.status.value, "FEASIBLE")
                    self.assertTrue(all(test(x, tau) for t in response.tickets for x in t.main))

    def test_hot_and_cold_never_overlap_and_full_history_is_used(self) -> None:
        early = [{**row, "main": [1, 2, 3, 4, 5, 6]} for row in abstract_history(100)]
        late = [{**row, "main": [7, 8, 9, 10, 11, 12]} for row in abstract_history(130)[100:]]
        found = {}
        for window in (20, 0):
            request = parse_request({"game": "P", "m": 1, "history": early + late,
                                     "conditions": only(S06={"W": window, "hot_n": 6,
                                                             "cold_n": 32})})
            ctx = build_context(request)
            self.assertFalse((ctx.hot & ctx.cold).any())
            self.assertEqual((int(ctx.hot.sum()), int(ctx.cold.sum())), (6, 32))
            found[window] = np.flatnonzero(ctx.hot).tolist()
        self.assertEqual(found, {20: [7, 8, 9, 10, 11, 12], 0: [1, 2, 3, 4, 5, 6]})


class InvariantTest(unittest.TestCase):
    def assert_valid(self, payload: dict) -> None:
        response = generate(payload)
        self.assertEqual(response.status.value, "FEASIBLE", response.diagnostics.messages)
        request = parse_request(payload)
        self.assertEqual(verify_tickets(request, response.tickets, response.applied_conditions,
                                        suspended=response.suspended), [])
        mains = [t.main for t in response.tickets]
        self.assertEqual(len(mains), request.m)
        self.assertEqual(len(mains), len(set(mains)))
        for main in mains:
            self.assertEqual((len(main), len(set(main))), (6, 6))
            self.assertTrue(all(1 <= x <= request.game.n for x in main))
        flat = [x for main in mains for x in main]
        if request.h4_disjoint:
            self.assertEqual(len(flat), len(set(flat)))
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

    def test_all_fourteen_conditions_with_abstract_history(self) -> None:
        for game, n, m in (("L", 49, 8), ("P", 38, 6)):
            with self.subTest(game=game):
                payload = {"game": game, "m": m, "seed": 11,
                           "history": abstract_random_history(600, n)}
                self.assert_valid(payload)
                response = generate(payload)
                self.assertEqual(response.suspended, [])
                self.assertEqual([c for c, v in response.applied_conditions.items() if v.enabled],
                                 list(CONDITION_IDS))

    def test_h6_off_keeps_h4(self) -> None:
        self.assert_valid({"game": "P", "m": 6, "seed": 2, "h6_second_disjoint": False,
                           "previous_draw": ABSTRACT_PREVIOUS})

    def test_identical_tickets_never_appear(self) -> None:
        # only {1..6} and {1..5,7} sum to 21 or 22
        response = generate({"game": "P", "m": 5, "seed": 4, "h4_disjoint": False,
                             "mode": "strict", "conditions": only(S03={"range": [21, 22]})})
        self.assertEqual(response.status.value, "PARTIAL")
        self.assertEqual(sorted(t.main for t in response.tickets),
                         [(1, 2, 3, 4, 5, 6), (1, 2, 3, 4, 5, 7)])
        self.assertIn("returned 2 of 5 tickets; proven maximum", response.shortfall_reason)


class ReproducibilityTest(unittest.TestCase):
    def test_same_input_same_output(self) -> None:
        payload = {"game": "P", "m": 4, "seed": 42, "history": abstract_random_history(600)}
        first, second = generate(payload).to_dict(), generate(payload).to_dict()
        self.assertEqual(first, second)
        other = generate({**payload, "seed": 43}).to_dict()
        self.assertNotEqual(first["tickets"], other["tickets"])

    def test_relaxed_result_equals_direct_run_of_applied_conditions(self) -> None:
        payload = {"game": "P", "m": 3, "seed": 8,
                   "conditions": only(S03={"range": [21, 21]}, S04={"c": 2})}
        relaxed = generate(payload)
        self.assertEqual(relaxed.status.value, "FEASIBLE")
        applied = {k: v.to_dict() for k, v in relaxed.applied_conditions.items()}
        direct = generate({**payload, "mode": "strict", "conditions": applied})
        self.assertEqual(direct.tickets, relaxed.tickets)


if __name__ == "__main__":
    unittest.main()

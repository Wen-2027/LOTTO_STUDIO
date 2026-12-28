"""Properties: enumeration, predicate agreement, invariants, reproducibility."""
from __future__ import annotations

import time
import unittest
from itertools import combinations
from math import comb
from unittest import mock

import numpy as np

from test_engine_support import DATA_CONDITIONS, only

from lotto_studio.domain import parse_request
from lotto_studio.engine import filters, generate, sampler, verify_tickets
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

    def test_an_exact_slice_of_the_space(self) -> None:
        """Every 997th combination of the whole space, four fixed legal parameter sets."""
        for game, n in (("L", 49), ("P", 38)):
            chunk = np.concatenate(list(iter_chunks(n)))[::997]
            masks = to_masks(chunk)
            for round_ in range(4):
                params = {
                    "S02": {"range": [round_, 3 + round_]},
                    "S03": {"range": [80 + 10 * round_, 160]},
                    "S04": {"c": 1 + round_},
                    "S05": {"tau": 10 + 7 * round_, "big": list(range(1 + round_))},
                    "S08": {"range": [round_, 6 + round_]},
                    "S09": {"M": 1 + round_},
                    "S10": {"u": 2 + round_, "v": 1 + round_},
                    "S11": {"range": [10 + 5 * round_, n - 1 - round_]},
                    "S12": {"p": 1 + round_, "q": 10 + 5 * round_},
                }
                request = parse_request({"game": game, "m": 1, "conditions": only(**params)})
                ctx = build_context(request)
                for cid in params:
                    condition = request.conditions[cid]
                    fast = build_predicate(cid, condition, ctx)(chunk, masks)
                    slow = [_passes(cid, condition.params, tuple(r), request)
                            for r in chunk.tolist()]
                    with self.subTest(game=game, round=round_, cid=cid):
                        self.assertEqual(fast.tolist(), slow)


class SpeedPathTest(unittest.TestCase):
    """The faster paths give what the plain ones give, on the combination space."""

    def test_masks_alone_equal_masks_with_numbers(self) -> None:
        for n in (38, 49):
            pairs = zip(iter_blocks(n), iter_blocks(n, numbers=False), strict=True)
            for (_, masks), (none, alone) in pairs:
                self.assertIsNone(none)
                self.assertTrue(np.array_equal(masks, alone))

    def test_predicate_in_steps_equals_one_pass(self) -> None:
        chunk, masks = next(iter_blocks(38))
        request = parse_request({"game": "P", "m": 1, "conditions": only(S08={"range": [6, 10]})})
        predicate = build_predicate("S08", request.conditions["S08"], build_context(request))
        for rows in (0, 1, filters.STEP_ROWS, filters.STEP_ROWS + 1, len(masks)):
            stepped = predicate(chunk[:rows], masks[:rows])
            with mock.patch.object(filters, "STEP_ROWS", len(masks)):
                whole = predicate(chunk[:rows], masks[:rows])
            self.assertTrue(np.array_equal(stepped, whole))

    def test_early_stop_answers_as_the_full_union_does(self) -> None:
        everything = np.concatenate([masks for _, masks in iter_blocks(38, numbers=False)])
        for low in (2, 8, 14, 20, 26, 32):           # rows made of numbers 1..low left out
            held = everything[(everything & np.uint64((1 << low) - 1)) == 0]
            union = int(np.bitwise_or.reduce(held)).bit_count() if len(held) else 0
            for remaining in range(1, 8):
                expected = len(held) >= remaining and (remaining == 1 or union >= 6 * remaining)
                self.assertEqual(sampler.Search._can_hold([held], [[]], remaining), expected)


class CacheTest(unittest.TestCase):
    """A rebuild after one changed condition equals a build from scratch."""

    def test_only_the_changed_condition_is_evaluated_again(self) -> None:
        off = {cid: {"enabled": False} for cid in DATA_CONDITIONS if cid != "S01"}
        payload = {"game": "P", "m": 1, "conditions": off}
        request = parse_request(payload)
        ctx = build_context(request)
        widened = parse_request({**payload, "conditions": {
            **off, "S05": {"params": {"big": [1, 2, 3, 4, 5]}}}}).conditions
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
    def test_sampling_is_proportional_to_weight(self) -> None:
        """P(A) = W(A) / sum W, two weight classes of rows the engine builds itself."""
        full = []
        for low, high in ((21, 22), (213, 213)):    # two rows, then one row
            request = parse_request({"game": "P", "m": 1,
                                     "conditions": only(S03={"range": [low, high]})})
            builder = CandidateBuilder(build_context(request))
            full += builder.build(request.conditions, time.monotonic() + 60).buckets
        self.assertEqual([len(rows) for rows in full], [2, 1])
        search = Search(m=1, disjoint=True, weights=[1.0, 4.0], rng=np.random.Generator(
            np.random.PCG64(7)), node_limit=10**9, deadline=time.monotonic() + 60)
        rows = [(int(mask), weight) for bucket, weight in zip(full, (1, 4)) for mask in bucket]
        hits = {mask: 0 for mask, _ in rows}
        draws = 24_000
        for _ in range(draws):
            hits[search.run(full)[0]] += 1  # type: ignore[index]
        for mask, weight in rows:
            p = weight / 6
            sigma = (draws * p * (1 - p)) ** 0.5
            self.assertLess(abs(hits[mask] - draws * p), 4 * sigma)


class SizeTest(unittest.TestCase):
    def test_big_numbers_start_above_24_and_19(self) -> None:
        for game, tau in (("L", 24), ("P", 19)):
            for big, test in (([6], lambda x, t: x > t), ([0], lambda x, t: x <= t)):
                with self.subTest(game=game, big=big):
                    response = generate({"game": game, "m": 3, "seed": 5,
                                         "conditions": only(S05={"big": big})})
                    self.assertEqual(response.status.value, "FEASIBLE")
                    self.assertTrue(all(test(x, tau) for t in response.tickets for x in t.main))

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
                self.assert_valid({"game": "P", "m": 6, "seed": seed})
        self.assert_valid({"game": "L", "m": 8, "seed": 3})

    def test_without_disjoint_constraints(self) -> None:
        self.assert_valid({"game": "P", "m": 50, "seed": 5, "h4_disjoint": False,
                           "h6_second_disjoint": False})

    def test_h6_off_keeps_h4(self) -> None:
        self.assert_valid({"game": "P", "m": 6, "seed": 2, "h6_second_disjoint": False})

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
        payload = {"game": "P", "m": 4, "seed": 42}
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

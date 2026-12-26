"""Filter bitmaps shared between requests change the speed only. Abstract input only."""
from __future__ import annotations

import time
import unittest
from unittest import mock

import numpy as np

from test_engine_support import ABSTRACT_PREVIOUS, abstract_random_history, locked, only

from lotto_studio.domain import CONDITION_IDS, GAMES, parse_request
from lotto_studio.engine import api, generate, sampler
from lotto_studio.engine.context import Context
from lotto_studio.engine.filters import build_predicate

P_HISTORY = abstract_random_history(120, 38, seed=3)
L_HISTORY = abstract_random_history(120, 49, seed=4)
EMPTY = only(S03={"range": [21, 21]}, S04={"c": 1})
# at most 3 disjoint tickets fit the locked S05, so relaxing cannot reach six
SHORT = locked(only(S05={"big": [6]}, S11={"range": [29, 32]}, S02={"range": [0, 6]},
                    S03={"range": [21, 213]}), "S05")
# one sum only: several tickets need S03 widened
NARROW = only(S02={"range": [3, 3]}, S03={"range": [120, 120]}, S04={"c": 1}, S08={},
              S09={}, S10={}, S11={}, S12={}, S14={"range": [0, 1]})


def _payload(game: str = "P", **extra: object) -> dict:
    history = P_HISTORY if game == "P" else L_HISTORY
    return {"game": game, "m": 3, "seed": 1, "history": history,
            "time_limit_ms": 120_000, **extra}


CASES: dict[str, dict] = {
    "defaults, weilicai": _payload(m=5),
    "defaults, lotto": _payload("L", m=5),
    "defaults, weilicai, later period": _payload(m=5, seed=2, history=P_HISTORY[:-1]),
    "relaxed": _payload(m=5, conditions=NARROW),
    "relaxed, overlapping tickets": _payload(m=5, h4_disjoint=False, conditions=NARROW),
    "partial after relaxing": _payload(m=6, conditions=SHORT),
    "partial by capacity": _payload(m=7),
    "infeasible, strict": _payload(m=1, mode="strict", conditions=EMPTY),
    "infeasible, locked": _payload(m=1, conditions=locked(EMPTY, "S03", "S04")),
    "stopped by node_limit": _payload(m=5, node_limit=2),
    "previous draw only": _payload(m=2, history=[], previous_draw=ABSTRACT_PREVIOUS),
}


class SameResponseTest(unittest.TestCase):
    def test_cold_and_warm_cache_give_the_uncached_response(self) -> None:
        shared: sampler.SharedBitmaps = {}
        seen = set()
        # the refinement cap is wall clock: keep it out of an exact comparison
        with mock.patch.object(api, "REFINE_TIME_LIMIT_S", 120.0):
            for name, payload in CASES.items():
                with self.subTest(case=name):
                    plain = generate(payload, shared_bitmaps={}).to_dict()   # nothing kept
                    for _ in range(2):
                        cached = generate(payload, shared_bitmaps=shared).to_dict()
                        self.assertEqual(cached, plain)
                    seen.add((plain["status"], bool(plain["relaxation_log"])))
        self.assertLessEqual({("FEASIBLE", False), ("FEASIBLE", True), ("PARTIAL", True),
                              ("PARTIAL", False), ("INFEASIBLE", False)}, seen)
        self.assertEqual({key[0] for key in shared}, {38, 49})
        self.assertLessEqual({key[1] for key in shared}, sampler.HISTORY_FREE)


class SharedCacheTest(unittest.TestCase):
    def _build(self, payload: dict, shared: sampler.SharedBitmaps,
               deadline: float = 60.0) -> sampler.Candidate:
        request = parse_request(payload)
        ctx = api.build_context(request)
        return sampler.CandidateBuilder(ctx, shared).build(
            request.conditions, time.monotonic() + deadline)

    def test_shared_filters_cannot_read_history(self) -> None:
        none = None
        for game in GAMES.values():
            bare = Context(game.n, none, none, none, none, none, none, none)  # type: ignore[arg-type]
            conditions = parse_request({"game": game.code, "m": 1}).conditions
            for cid in CONDITION_IDS:
                if cid in sampler.HISTORY_FREE:
                    with self.subTest(game=game.code, cid=cid):
                        chunk = np.arange(1, 7, dtype=np.int16).reshape(1, 6)
                        build_predicate(cid, conditions[cid], bare)(
                            chunk, np.array([63], dtype=np.uint64))
        self.assertFalse({"S01", "S06", "S07", "S13", "S14"} & sampler.HISTORY_FREE)

    def test_a_shared_filter_is_evaluated_once_per_value_and_pool(self) -> None:
        shared: sampler.SharedBitmaps = {}
        narrow = only(S03={"range": [100, 130]})
        first = self._build(_payload(conditions=narrow), shared)
        with mock.patch.object(sampler, "build_predicate", side_effect=AssertionError):
            again = self._build(_payload(conditions=narrow), shared)
        self.assertTrue(again.same_rows(first.bits))
        self.assertEqual(again.counts, first.counts)
        for payload in (_payload(conditions=only(S03={"range": [99, 130]})),
                        _payload("L", conditions=narrow),
                        _payload(conditions=locked(narrow, "S03"))):
            size = len(shared)
            self._build(payload, shared)
            self.assertEqual(len(shared), size + 1)
        block = next(iter(shared.values()))[1][0]
        with self.assertRaises(ValueError):
            block[0] = 0

    def test_the_cache_is_bounded_and_a_stopped_build_adds_nothing(self) -> None:
        shared: sampler.SharedBitmaps = {}
        with self.assertRaises(sampler.LimitHit):
            self._build(_payload(), shared, deadline=-1.0)
        self.assertEqual(shared, {})
        with mock.patch.object(sampler, "SHARED_MAX_ENTRIES", 2):
            self._build(_payload(), shared)
        self.assertEqual(len(shared), 2)


class ProcessCacheTest(unittest.TestCase):
    def test_a_later_request_reuses_history_free_filters_and_answers_the_same(self) -> None:
        payload = _payload(m=5)
        plain = generate(payload, shared_bitmaps={}).to_dict()
        with mock.patch.object(api, "PROCESS_BITMAPS", sampler.RecentBitmaps()) as kept:
            self.assertEqual(generate(payload).to_dict(), plain)
            self.assertTrue(kept)
            self.assertLessEqual({key[1] for key in kept}, sampler.HISTORY_FREE)
            with mock.patch.object(sampler, "build_predicate",
                                   wraps=sampler.build_predicate) as spy:
                self.assertEqual(generate(payload).to_dict(), plain)
            self.assertFalse({call.args[0] for call in spy.call_args_list} & sampler.HISTORY_FREE)

    def test_least_recently_used_entries_leave_first(self) -> None:
        def entry(size: int) -> tuple:
            return None, [np.zeros(size, dtype=np.uint8)], 0

        with mock.patch.object(sampler, "PROCESS_MAX_BYTES", 100):
            kept = sampler.RecentBitmaps()
            kept[("a",)], kept[("b",)] = entry(40), entry(40)
            self.assertIsNotNone(kept.get(("a",)))           # "b" is now the oldest
            self.assertIsNone(kept.get(("missing",)))
            kept[("c",)] = entry(40)
            self.assertEqual(list(kept), [("a",), ("c",)])
            kept[("too big",)] = entry(101)
            self.assertEqual(list(kept), [])

    def test_there_is_always_room_for_a_new_entry(self) -> None:
        kept = sampler.RecentBitmaps()
        for i in range(sampler.SHARED_MAX_ENTRIES + 5):
            kept[(i,)] = None, [], 0
        self.assertLess(len(kept), sampler.SHARED_MAX_ENTRIES)
        self.assertIn((sampler.SHARED_MAX_ENTRIES + 4,), kept)


if __name__ == "__main__":
    unittest.main()

"""count_passes: exact counts, agreement with generate, error states, bounded memory."""
from __future__ import annotations

import json
import tracemalloc
import unittest
from math import comb
from unittest import mock

from test_engine_support import ABSTRACT_PREVIOUS, abstract_history, locked, only

from lotto_studio.domain import GAMES, param_bounds
from lotto_studio.engine import api, count_passes, generate


class CountTest(unittest.TestCase):
    def test_defaults_without_data_and_generate_agree(self) -> None:
        # |F| confirmed by a separate brute force outside this code base
        for game, n, joint in (("L", 49, 6_674_396), ("P", 38, 1_302_965)):
            with self.subTest(game=game):
                payload = {"game": game, "m": 1, "seed": 1}
                result = count_passes(payload)
                self.assertIsNone(result.error)
                self.assertEqual((result.total_count, result.joint_count), (comb(n, 6), joint))
                response = generate(payload)
                self.assertEqual(response.diagnostics.feasible_count, joint)
                self.assertEqual(result.pass_count_by_condition,
                                 response.diagnostics.pass_count_by_condition)
                self.assertEqual([s.condition for s in result.suspended],
                                 ["S06", "S07", "S13", "S14"])

    def test_single_condition_exact_count(self) -> None:
        result = count_passes({"game": "P", "m": 1, "conditions": only(S02={"range": [6, 6]})})
        self.assertEqual(result.pass_count_by_condition, {"S02": comb(19, 6)})
        self.assertEqual(result.joint_count, comb(19, 6))

    def test_nothing_enabled_and_empty_joint(self) -> None:
        nothing = count_passes({"game": "P", "m": 1, "conditions": only()})
        self.assertEqual((nothing.joint_count, nothing.pass_count_by_condition), (comb(38, 6), {}))
        empty = count_passes({"game": "P", "m": 1,
                              "conditions": only(S03={"range": [21, 21]}, S04={"c": 1})})
        self.assertEqual((empty.error, empty.joint_count), (None, 0))
        self.assertGreater(empty.pass_count_by_condition["S03"], 0)

    def test_s01_is_ignored_and_m_too(self) -> None:
        result = count_passes({"game": "L", "m": 40, "conditions": locked({}, "S01")})
        self.assertIsNone(result.error)
        self.assertEqual(result.joint_count, 6_674_396)
        self.assertNotIn("S01", [s.condition for s in result.suspended])
        self.assertNotIn("S01", result.pass_count_by_condition)

    def test_history_condition(self) -> None:
        payload = {"game": "P", "m": 1, "conditions": only(S13={"W": 50, "cmax": 3})}
        short = count_passes(payload)
        self.assertEqual((short.error, short.joint_count), (None, comb(38, 6)))
        self.assertEqual([s.condition for s in short.suspended], ["S13"])
        stopped = count_passes({**payload, "conditions": locked(payload["conditions"], "S13")})
        self.assertEqual((stopped.error.value, stopped.joint_count, stopped.suspended),
                         ("DATA_UNAVAILABLE", None, []))
        full = count_passes({**payload, "history": abstract_history(60)})
        self.assertEqual((full.error, full.suspended), (None, []))
        self.assertEqual(full.joint_count, full.pass_count_by_condition["S13"])

    def test_invalid_and_limits(self) -> None:
        for payload in (None, {"game": "P"}, {"game": "P", "m": 1, "conditions": {"S99": {}}}):
            self.assertEqual(count_passes(payload).error.value, "INVALID_REQUEST")
        slow = count_passes({"game": "L", "m": 1, "time_limit_ms": 1})
        self.assertEqual((slow.error.value, slow.joint_count, slow.pass_count_by_condition),
                         ("UNKNOWN", None, {}))
        with api._COUNT_LOCK:
            busy = count_passes({"game": "P", "m": 1, "time_limit_ms": 20})
        self.assertEqual(busy.error.value, "UNKNOWN")
        self.assertFalse(api._COUNT_LOCK.locked())

    def test_generate_is_not_busy_while_counting(self) -> None:
        real, seen = api.iter_filtered, []
        request = {"game": "P", "m": 1, "seed": 1, "time_limit_ms": 20_000,
                   "previous_draw": ABSTRACT_PREVIOUS}

        def patched(*args: object) -> object:
            # generate() enumerates through sampler, so only the count is intercepted
            self.assertTrue(api._COUNT_LOCK.locked())
            seen.append(generate(request))
            return real(*args)  # type: ignore[arg-type]

        with mock.patch.object(api, "iter_filtered", patched):
            result = count_passes({"game": "P", "m": 1})
        self.assertIsNone(result.error)
        self.assertEqual([r.status.value for r in seen], ["FEASIBLE"])

    def test_counting_is_not_blocked_by_generation(self) -> None:
        with api._MEMORY_LOCK:
            result = count_passes({"game": "P", "m": 1, "conditions": only()})
        self.assertIsNone(result.error)

    def test_counting_keeps_no_candidates(self) -> None:
        tracemalloc.start()
        try:
            count_passes({"game": "L", "m": 1, "conditions": only()})
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, comb(49, 6) * 8 // 2)  # far below storing F

    def test_to_dict_and_exports(self) -> None:
        data = count_passes({"game": "P", "m": 1, "conditions": only()}).to_dict()
        self.assertEqual(json.loads(json.dumps(data))["error"], None)
        self.assertEqual(param_bounds(GAMES["P"], "S03"), {"range": (21, 213)})


if __name__ == "__main__":
    unittest.main()

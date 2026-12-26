"""Contract: validation, defaults, history_hash, data degradation."""
from __future__ import annotations

import hashlib
import json
import unittest

from test_engine_support import DATA_CONDITIONS, locked, only

from lotto_studio.domain import CONDITION_IDS, DEFAULT_RELAX_ORDER, parse_request
from lotto_studio.engine import generate


class InvalidRequestTest(unittest.TestCase):
    def test_rejected_payloads(self) -> None:
        base = {"game": "P", "m": 1}
        bad = [
            None, [], {}, {"game": "X", "m": 1}, {"game": ["P"], "m": 1},
            {**base, "m": 0}, {**base, "m": True}, {**base, "m": 1.0}, {**base, "m": "1"},
            {**base, "mode": "loose"}, {**base, "extra_field": 1},
            {**base, "h4_disjoint": 1}, {**base, "seed": -1}, {**base, "seed": 2**32},
            {**base, "node_limit": 0}, {**base, "time_limit_ms": None},
            {**base, "h4_disjoint": False, "m": 51},
            {**base, "conditions": {"S15": {}}}, {**base, "conditions": []},
            {**base, "conditions": {"S02": {"foo": 1}}},
            {**base, "conditions": {"S02": {"params": {"c": 1}}}},
            {**base, "conditions": {"S02": {"params": {"range": [4, 2]}}}},
            {**base, "conditions": {"S02": {"params": {"range": [0, 7]}}}},
            {**base, "conditions": {"S02": {"params": {"range": [2]}}}},
            {**base, "conditions": {"S01": {"params": {"beta": float("nan")}}}},
            {**base, "conditions": {"S01": {"params": {"beta": 4.5}}}},
            {**base, "conditions": {"S03": {"params": {"range": [21, 214]}}}},
            {**base, "conditions": {"S13": {"params": {"W": 50, "cmax": 51}}}},
            {**base, "previous_draw": 5}, {**base, "previous_draw": {}},
            {**base, "history": None}, {**base, "history": "x"}, {**base, "history": [None]},
            {**base, "history": [{}]},
            {**base, "conditions": {"S01": {"params": {"beta": 10**400}}}},
            {**base, "conditions": {"S01": {"params": {"beta": -(10**400)}}}},
            {**base, 10**5000: 1}, {**base, "mode": []}, {**base, "game": {}},
        ]
        order = list(DEFAULT_RELAX_ORDER)
        bad += [{**base, "relax_order": value} for value in (
            "S13", 13, {}, [], order[:-1], order + ["S13"], order[:-1] + ["S13"],
            order[:-1] + ["S01"], order[:-1] + [None], order[:-1] + [["S03"]])]
        for cid, params in (
                ("S01", {"beta_prev": -0.1}), ("S01", {"beta_prev": 4.1}),
                ("S01", {"beta_prev": True}), ("S05", {"range": [1, 6]}), ("S05", {"tau": 38}),
                ("S05", {"big": []}), ("S05", {"big": [2, 2]}), ("S05", {"big": [7]}),
                ("S05", {"big": [2.0]}), ("S05", {"big": 3}), ("S05", {"big": [[1]]}),
                ("S06", {"h": 10}), ("S06", {"W": 9}), ("S06", {"W": -1}), ("S06", {"W": 5001}),
                ("S06", {"hot_n": 0}), ("S06", {"cold_n": 38}), ("S06", {"hot_n": 25}),
                ("S06", {"hot_n": 20, "cold_n": 19})):
            bad.append({**base, "conditions": {cid: {"params": params}}})
        for index, payload in enumerate(bad):
            with self.subTest(index=index):
                response = generate(payload)
                self.assertEqual(response.status.value, "INVALID_REQUEST")
                self.assertEqual(response.tickets, [])
                self.assertTrue(response.diagnostics.messages)

    def test_defaults(self) -> None:
        request = parse_request({"game": "L", "m": 1})
        self.assertEqual(request.mode, "auto_relax")
        self.assertEqual((request.node_limit, request.time_limit_ms), (2_000_000, 30_000))
        self.assertEqual([c for c, v in request.conditions.items() if v.enabled],
                         list(CONDITION_IDS))
        self.assertFalse(any(v.locked for v in request.conditions.values()))
        self.assertEqual(request.relax_order, ("S13", "S12", "S11", "S10", "S09", "S08", "S07",
                                               "S06", "S14", "S05", "S04", "S02", "S03"))
        params = {cid: dict(v.params) for cid, v in request.conditions.items()}
        self.assertEqual(params["S01"], {"r": 2, "beta": 0.5, "beta_prev": 0.0})
        self.assertEqual(params["S05"], {"tau": 24, "big": (2, 3, 4)})
        self.assertEqual(params["S06"], {"W": 50, "hot_n": 9, "cold_n": 14,
                                         "hot_range": (0, 3), "cold_range": (0, 2)})
        self.assertEqual(params["S13"], {"W": 500, "cmax": 12})
        self.assertEqual(parse_request({"game": "P", "m": 1}).conditions["S05"].params["tau"], 19)

    def test_omitted_entry_keys_and_lists(self) -> None:
        request = parse_request({"game": "L", "m": 1, "conditions": {
            "S05": {"params": {"big": [4, 0, 2]}}, "S06": {"params": {"W": 0}}},
            "relax_order": list(reversed(DEFAULT_RELAX_ORDER))})
        self.assertTrue(request.conditions["S05"].enabled)
        self.assertEqual(request.conditions["S05"].params["big"], (0, 2, 4))
        self.assertEqual(request.conditions["S05"].to_dict()["params"]["big"], [0, 2, 4])
        self.assertEqual(request.conditions["S06"].params["W"], 0)
        self.assertEqual(request.relax_order[0], "S03")


class DataTest(unittest.TestCase):
    def test_hash_of_no_history(self) -> None:
        empty = generate({"game": "P", "m": 7, "seed": 1})
        self.assertEqual(empty.history_hash, hashlib.sha256(b"").hexdigest())

    def test_default_request_without_data_suspends_and_says_so(self) -> None:
        response = generate({"game": "P", "m": 5, "seed": 1})
        self.assertEqual(response.status.value, "FEASIBLE", response.diagnostics.messages)
        self.assertEqual((len(response.tickets), response.requested), (5, 5))
        self.assertEqual([s.condition for s in response.suspended], list(DATA_CONDITIONS))
        self.assertEqual(response.suspended[0].reason, "previous draw missing")
        self.assertEqual(response.suspended[1].reason, "needs 50 periods of history, got 0")
        self.assertEqual(response.relaxation_log, [])
        for cid in CONDITION_IDS:
            self.assertEqual(response.applied_conditions[cid].enabled, cid not in DATA_CONDITIONS)

    def test_locked_condition_without_data_stops(self) -> None:
        for mode in ("strict", "auto_relax"):
            with self.subTest(mode=mode):
                response = generate({"game": "P", "m": 1, "mode": mode,
                                     "conditions": locked({}, "S01", "S07", "S13")})
                self.assertEqual(response.status.value, "DATA_UNAVAILABLE")
                self.assertEqual((response.tickets, response.relaxation_log, response.suspended),
                                 ([], [], []))
                text = " | ".join(response.diagnostics.messages)
                self.assertEqual(len(response.diagnostics.messages), 3, text)
                for cid in ("S01", "S07", "S13"):
                    self.assertIn(cid, text)

    def test_disabled_condition_is_not_reported(self) -> None:
        response = generate({"game": "P", "m": 1, "conditions": only()})
        self.assertEqual((response.status.value, response.suspended), ("FEASIBLE", []))

    def test_response_is_json_and_seed_returned(self) -> None:
        response = generate({"game": "P", "m": 2})
        data = json.loads(json.dumps(response.to_dict(), allow_nan=False))
        self.assertEqual(data["status"], "FEASIBLE")
        self.assertTrue(0 <= data["seed"] < 2**32)
        self.assertTrue(data["rng_version"].endswith("/PCG64/engine-4"))
        self.assertEqual((data["requested"], data["shortfall_reason"]), (2, None))
        self.assertEqual([s["condition"] for s in data["suspended"]], list(DATA_CONDITIONS))
        self.assertEqual(data["applied_conditions"]["S05"]["params"]["big"], [2, 3, 4])
        invalid = generate(None).to_dict()
        self.assertEqual((invalid["requested"], invalid["suspended"]), (0, []))


if __name__ == "__main__":
    unittest.main()

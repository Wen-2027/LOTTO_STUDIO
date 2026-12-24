"""Contract: validation, status values, history_hash, data availability."""
from __future__ import annotations

import hashlib
import json
import unittest

from test_engine_support import ABSTRACT_PREVIOUS, abstract_history, only

from lotto_studio.domain import RequestError, parse_request
from lotto_studio.engine import generate


class InvalidRequestTest(unittest.TestCase):
    def test_rejected_payloads(self) -> None:
        draw = abstract_history(1)[0]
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
            {**base, "previous_draw": {"main": [1, 1, 2, 3, 4, 5]}},
            {**base, "previous_draw": {"main": [1, 2, 3, 4, 5, 39]}},
            {**base, "previous_draw": {"main": [1, 2, 3, 4, 5, None]}},
            {**base, "history": None}, {**base, "history": [draw, draw]},
            {**base, "history": [{**draw, "date": "1900-02-30"}]},
            {**base, "history": [{**draw, "period": "a,b"}]},
            {**base, "history": [{**draw, "extra": 9}]},
            {**base, "history": [{**draw, "main": [1, 2, 3]}]},
            {**base, "conditions": {"S01": {"params": {"beta": 10**400}}}},
            {**base, "conditions": {"S01": {"params": {"beta": -(10**400)}}}},
            {**base, "history": [{**draw, "period": "9" * 5000}]},
            {**base, "history": [{**draw, "period": "x" * 33}]},
            {**base, "history": [{**draw, "period": "\ud800"}]},
            {**base, "history": [{**draw, "date": "1" * 5000}]},
            {**base, 10**5000: 1}, {**base, "mode": []}, {**base, "game": {}},
        ]
        for index, payload in enumerate(bad):
            with self.subTest(index=index):
                response = generate(payload)
                self.assertEqual(response.status.value, "INVALID_REQUEST")
                self.assertEqual(response.tickets, [])
                self.assertTrue(response.diagnostics.messages)

    def test_numeric_periods_compare_as_numbers(self) -> None:
        first, second = abstract_history(2)
        parse_request({"game": "P", "m": 1,
                       "history": [{**first, "period": "9"}, {**second, "period": "10"}]})
        with self.assertRaises(RequestError):
            parse_request({"game": "P", "m": 1,
                           "history": [{**first, "period": "10"}, {**second, "period": "010"}]})

    def test_defaults(self) -> None:
        request = parse_request({"game": "L", "m": 1})
        self.assertEqual(request.mode, "strict")
        self.assertEqual((request.node_limit, request.time_limit_ms), (2_000_000, 30_000))
        self.assertEqual([c for c, v in request.conditions.items() if v.enabled],
                         ["S01", "S02", "S03", "S04", "S05"])
        self.assertEqual(request.conditions["S13"].params["cmax"], 12)


class DataTest(unittest.TestCase):
    def test_history_hash_format(self) -> None:
        history = [{"period": "ABSTRACT-1", "date": "1900-01-01",
                    "main": [6, 5, 4, 3, 2, 1], "extra": None},
                   {"period": "ABSTRACT-2", "date": "1900-01-02",
                    "main": [1, 2, 3, 4, 5, 6], "extra": 8}]
        text = "ABSTRACT-1,1900-01-01,1,2,3,4,5,6,\nABSTRACT-2,1900-01-02,1,2,3,4,5,6,8\n"
        response = generate({"game": "P", "m": 1, "history": history})
        self.assertEqual(response.history_hash, hashlib.sha256(text.encode()).hexdigest())
        empty = generate({"game": "P", "m": 7})
        self.assertEqual(empty.history_hash, hashlib.sha256(b"").hexdigest())

    def test_default_request_without_history_is_unavailable(self) -> None:
        response = generate({"game": "P", "m": 1})
        self.assertEqual(response.status.value, "DATA_UNAVAILABLE")
        self.assertEqual(response.tickets, [])
        self.assertIn("S01", response.diagnostics.messages[0])

    def test_each_history_condition_reports_shortage(self) -> None:
        cases = {"S06": 49, "S07": 49, "S13": 499, "S14": 0}
        for cid, count in cases.items():
            with self.subTest(cid=cid):
                response = generate({"game": "P", "m": 1, "history": abstract_history(count),
                                     "conditions": {**only(), cid: {"enabled": True}}})
                self.assertEqual(response.status.value, "DATA_UNAVAILABLE")

    def test_previous_source(self) -> None:
        history = abstract_history(3)
        from_history = generate({"game": "P", "m": 1, "seed": 1, "history": history})
        from_user = generate({"game": "P", "m": 1, "seed": 1, "history": history,
                              "previous_draw": ABSTRACT_PREVIOUS})
        self.assertEqual(from_history.previous_source, "history")
        self.assertEqual(from_user.previous_source, "user")

    def test_response_is_json_and_seed_returned(self) -> None:
        response = generate({"game": "P", "m": 2, "previous_draw": ABSTRACT_PREVIOUS})
        data = json.loads(json.dumps(response.to_dict(), allow_nan=False))
        self.assertEqual(data["status"], "FEASIBLE")
        self.assertTrue(0 <= data["seed"] < 2**32)
        self.assertIn("PCG64", data["rng_version"])


if __name__ == "__main__":
    unittest.main()

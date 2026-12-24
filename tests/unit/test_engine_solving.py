"""Infeasibility proofs, limits and the auto-relax sequence."""
from __future__ import annotations

import unittest
from unittest import mock

from test_engine_support import ABSTRACT_PREVIOUS, only

from lotto_studio.domain import GAMES, Ticket, parse_request
from lotto_studio.engine import DEFAULT_RELAX_SEQUENCE, api, generate, verify_tickets
from lotto_studio.engine.relax import relaxation_steps


class ProofTest(unittest.TestCase):
    def check(self, payload: dict, proof: int) -> None:
        response = generate({"seed": 1, **payload})
        self.assertEqual(response.status.value, "INFEASIBLE", response.diagnostics.messages)
        self.assertEqual(response.diagnostics.proof, proof)
        self.assertEqual(response.tickets, [])

    def test_proof_1_empty_set(self) -> None:
        self.check({"game": "P", "m": 1, "conditions": only(S03={"range": [21, 21]},
                                                           S04={"c": 1})}, 1)

    def test_proof_2_capacity_never_relaxes(self) -> None:
        for payload in ({"game": "L", "m": 9}, {"game": "P", "m": 7},
                        {"game": "P", "m": 9, "h4_disjoint": False}):
            with self.subTest(payload=payload):
                self.check({**payload, "mode": "auto_relax"}, 2)
                self.assertEqual(generate({**payload, "mode": "auto_relax"}).relaxation_log, [])

    def test_proof_3_counting(self) -> None:
        self.check({"game": "P", "m": 6, "conditions": only(S05={"range": [2, 6]})}, 3)
        self.check({"game": "L", "m": 8, "conditions": only(S02={"range": [4, 6]})}, 3)

    def test_proof_4_sum(self) -> None:
        self.check({"game": "L", "m": 8, "conditions": only(S03={"range": [21, 100]})}, 4)
        self.check({"game": "L", "m": 8, "conditions": only(S03={"range": [200, 279]})}, 4)

    def test_proof_5_exhaustive_search(self) -> None:
        runs = only(S11={"range": [5, 5]}, S03={"range": [21, 75]})
        self.check({"game": "L", "m": 3, "conditions": runs}, 5)
        single = only(S03={"range": [21, 21]})
        self.check({"game": "P", "m": 2, "h4_disjoint": False, "conditions": single}, 5)


class LimitTest(unittest.TestCase):
    def check(self, payload: dict, limit: str) -> None:
        response = generate({"game": "P", "m": 3, "seed": 1, "mode": "auto_relax",
                             "previous_draw": ABSTRACT_PREVIOUS, **payload})
        self.assertEqual(response.status.value, "UNKNOWN")
        self.assertEqual(response.diagnostics.limit_hit, limit)
        self.assertEqual((response.tickets, response.relaxation_log), ([], []))

    def test_node_limit(self) -> None:
        self.check({"node_limit": 2}, "node_limit")

    def test_time_limit(self) -> None:
        self.check({"time_limit_ms": 1}, "time_limit_ms")

    def test_failed_verification_releases_nothing(self) -> None:
        with mock.patch.object(api, "verify_tickets", return_value=["forced"]):
            response = generate({"game": "P", "m": 1, "previous_draw": ABSTRACT_PREVIOUS})
        self.assertEqual((response.status.value, response.tickets), ("UNKNOWN", []))


class RelaxTest(unittest.TestCase):
    def steps(self, conditions: dict) -> list:
        request = parse_request({"game": "L", "m": 1, "conditions": conditions})
        return list(relaxation_steps(GAMES["L"], request.conditions, DEFAULT_RELAX_SEQUENCE))

    def test_order_accumulation_and_truncation(self) -> None:
        steps = self.steps(only(S02={"range": [1, 5]}, S04={"c": 5}, S12={"p": 1, "q": 40}))
        summary = [(cid, after.enabled, dict(after.params)) for cid, _, after in steps]
        self.assertEqual(summary, [
            ("S12", True, {"p": 1, "q": 44}),       # p clamped; q truncated at n-5
            ("S12", False, {"p": 1, "q": 44}),      # later no-op steps are not recorded
            ("S04", True, {"c": 6}),
            ("S04", False, {"c": 6}),
            ("S02", True, {"range": (0, 6)}),
            ("S02", False, {"range": (0, 6)}),
        ])

    def test_locked_disabled_and_s01_never_move(self) -> None:
        conditions = only(S01={}, S02={"range": [3, 3]})
        conditions["S02"]["locked"] = True
        self.assertEqual(self.steps(conditions), [])

    def test_relaxes_until_feasible_and_logs(self) -> None:
        payload = {"game": "P", "m": 6, "seed": 9, "mode": "auto_relax",
                   "conditions": only(S05={"range": [2, 6]})}
        response = generate(payload)
        self.assertEqual(response.status.value, "FEASIBLE")
        (entry,) = response.relaxation_log
        self.assertEqual(entry.condition, "S05")
        self.assertEqual(entry.before["params"]["range"], [2, 6])
        self.assertEqual(entry.after["params"]["range"], [1, 6])
        self.assertIn("proof 3", entry.reason)
        self.assertEqual(verify_tickets(parse_request(payload), response.tickets,
                                        response.applied_conditions), [])
        strict = generate({**payload, "mode": "strict"})
        self.assertEqual(strict.status.value, "INFEASIBLE")

    def test_locked_condition_stays_infeasible(self) -> None:
        conditions = only(S05={"range": [2, 6]}, S04={"c": 2})
        conditions["S05"]["locked"] = True
        response = generate({"game": "P", "m": 6, "seed": 1, "mode": "auto_relax",
                             "conditions": conditions})
        self.assertEqual(response.status.value, "INFEASIBLE")
        self.assertTrue(response.applied_conditions["S05"].enabled)
        self.assertEqual({e.condition for e in response.relaxation_log}, {"S04"})


class VerifierTest(unittest.TestCase):
    def test_detects_violations(self) -> None:
        payload = {"game": "P", "m": 2, "previous_draw": ABSTRACT_PREVIOUS}
        request = parse_request(payload)
        run = Ticket((1, 2, 3, 4, 5, 6), 1)
        errors = " | ".join(verify_tickets(request, [run, run], request.conditions))
        for expected in ("H4", "H6", "identical", "S03",
                         "S04", "S05"):
            self.assertIn(expected, errors)
        bad = verify_tickets(request, [Ticket((1, 1, 2, 3, 4, 99), None)], request.conditions)
        self.assertTrue(any("H1-H3" in e for e in bad))


if __name__ == "__main__":
    unittest.main()

"""Infeasibility proofs, limits, PARTIAL results and the auto-relax sequence."""
from __future__ import annotations

import dataclasses
import threading
import time
import tracemalloc
import unittest
from unittest import mock

import numpy as np

from test_engine_support import locked, only

from lotto_studio.domain import DEFAULT_RELAX_ORDER, GAMES, Response, parse_request
from lotto_studio.engine import (DEFAULT_RELAX_SEQUENCE, api, count_passes, generate,
                                 verify_tickets)
from lotto_studio.engine.context import build_context
from lotto_studio.engine.relax import relaxation_steps
from lotto_studio.engine.sampler import CandidateBuilder, LimitHit, Search, nth_free

EMPTY = only(S03={"range": [21, 21]}, S04={"c": 1})   # nothing sums to 21 without a run


# Six tickets of sum 117 with small gaps: the search runs far past any limit used here.
# A real search on a real clock, so nothing is injected.
LONG = {"game": "P", "m": 6, "seed": 1, "conditions": only(S03={"range": [117, 117]},
                                                           S12={"p": 1, "q": 8})}


def _rows(conditions: dict, required: int = 0) -> np.ndarray:
    """Candidate masks the engine itself builds for legal settings (no history)."""
    request = parse_request({"game": "P", "m": 1, "conditions": conditions})
    builder = CandidateBuilder(build_context(request), required=required)
    (rows,) = builder.build(request.conditions, time.monotonic() + 60).buckets
    return rows


def _search(m: int, disjoint: bool, node_limit: int = 10**6) -> Search:
    return Search(m=m, disjoint=disjoint, weights=[1.5] * 7, node_limit=node_limit,
                  rng=np.random.Generator(np.random.PCG64(1)),
                  deadline=time.monotonic() + 60)


def _traced_peak(action: object) -> int:
    tracemalloc.start()
    try:
        action()  # type: ignore[operator]
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


class SolvingCase(unittest.TestCase):
    def check_partial(self, payload: dict, count: int, proven: bool = True) -> Response:
        response = generate({"seed": 1, **payload})
        self.assertEqual(response.status.value, "PARTIAL", response.diagnostics.messages)
        self.assertEqual((len(response.tickets), response.requested), (count, payload["m"]))
        self.assertEqual(verify_tickets(
            parse_request(payload), response.tickets, response.applied_conditions,
            suspended=response.suspended, partial=True), [])
        verdict = "proven maximum" if proven else "not proven maximum"
        self.assertTrue(response.shortfall_reason.endswith(
            f"; returned {count} of {payload['m']} tickets; {verdict}"), response.shortfall_reason)
        return response

    def check_infeasible(self, payload: dict, proof: int) -> Response:
        response = generate({"seed": 1, **payload})
        self.assertEqual(response.status.value, "INFEASIBLE", response.diagnostics.messages)
        self.assertEqual(response.diagnostics.proof, proof)
        self.assertEqual((response.tickets, response.shortfall_reason), ([], None))
        return response


class ProofTest(SolvingCase):
    def test_proof_1_empty_set(self) -> None:
        self.check_infeasible({"game": "P", "m": 1, "mode": "strict", "conditions": EMPTY}, 1)
        conditions = locked(EMPTY, "S03", "S04")
        response = self.check_infeasible({"game": "P", "m": 1, "conditions": conditions}, 1)
        self.assertEqual(response.relaxation_log, [])

    def test_proof_2_capacity_gives_capacity_tickets_and_never_relaxes(self) -> None:
        cases = (({"game": "L", "m": 9}, 8, "H4"), ({"game": "P", "m": 7}, 6, "H4"),
                 ({"game": "P", "m": 9, "h4_disjoint": False}, 8, "H6"),
                 ({"game": "P", "m": 60}, 6, "H4"))
        for payload, count, rule in cases:
            with self.subTest(payload=payload):
                response = self.check_partial(payload, count)
                self.assertEqual((response.diagnostics.proof, response.relaxation_log), (2, []))
                self.assertIn(f"{rule} allows at most {count}", response.shortfall_reason)

    def test_proof_2_with_nothing_to_give(self) -> None:
        response = self.check_infeasible({"game": "P", "m": 7, "conditions": EMPTY}, 2)
        self.assertEqual(response.relaxation_log, [])
        self.assertTrue(response.applied_conditions["S03"].enabled)

    def test_proof_2_with_fewer_than_capacity(self) -> None:
        response = self.check_partial(
            {"game": "P", "m": 7, "conditions": only(S05={"big": [4, 5, 6]})}, 4)
        self.assertEqual((response.diagnostics.proof, response.relaxation_log), (2, []))

    def test_proof_3_counting(self) -> None:
        for game, m, conditions, count in (("P", 6, only(S05={"big": [4, 5, 6]}), 4),
                                           ("L", 8, only(S02={"range": [4, 6]}), 6)):
            with self.subTest(game=game):
                response = self.check_partial(
                    {"game": game, "m": m, "mode": "strict", "conditions": conditions}, count)
                self.assertEqual(response.diagnostics.proof, 3)

    def test_proof_4_sum(self) -> None:
        for bounds in ([21, 100], [200, 279]):
            with self.subTest(bounds=bounds):
                response = self.check_partial(
                    {"game": "L", "m": 8, "mode": "strict",
                     "conditions": only(S03={"range": bounds})}, 5)
                self.assertEqual(response.diagnostics.proof, 4)

    def test_proof_5_exhaustive_search(self) -> None:
        runs = only(S11={"range": [5, 5]}, S03={"range": [21, 75]})
        response = self.check_partial(
            {"game": "L", "m": 3, "mode": "strict", "conditions": runs}, 2)
        self.assertEqual(response.diagnostics.proof, 5)
        single = only(S03={"range": [21, 21]})
        response = self.check_partial(
            {"game": "P", "m": 2, "mode": "strict", "h4_disjoint": False, "conditions": single}, 1)
        self.assertEqual(response.diagnostics.proof, 5)


class LimitTest(SolvingCase):
    BASE = {"game": "P", "m": 3, "seed": 1}

    def test_node_limit_keeps_what_was_found_and_never_relaxes(self) -> None:
        for limit in (1, 2):
            with self.subTest(limit=limit):
                response = self.check_partial({**self.BASE, "node_limit": limit}, limit, False)
                diag = response.diagnostics
                self.assertEqual((diag.limit_hit, diag.proof, diag.nodes),
                                 ("node_limit", None, limit))
                self.assertEqual(response.relaxation_log, [])
                self.assertIn("stopped by node_limit", response.shortfall_reason)

    def test_time_limit_never_relaxes(self) -> None:
        response = generate({**self.BASE, "time_limit_ms": 1})
        self.assertEqual(response.status.value, "UNKNOWN")
        self.assertEqual(response.diagnostics.limit_hit, "time_limit_ms")
        self.assertEqual((response.tickets, response.relaxation_log, response.shortfall_reason),
                         ([], [], None))

    def test_timeout_during_a_search_does_not_relax(self) -> None:
        response = generate({**LONG, "time_limit_ms": 2_000})
        diag = response.diagnostics
        self.assertIn(response.status.value, ("PARTIAL", "UNKNOWN"), diag.messages)
        self.assertEqual((diag.limit_hit, diag.proof, response.relaxation_log),
                         ("time_limit_ms", None, []))
        self.assertGreater(diag.nodes, 0)          # the limit ended a search, not the build
        self.assertEqual(response.applied_conditions["S03"].params["range"], (117, 117))
        self.assertEqual(response.applied_conditions["S12"].params["q"], 8)

    def test_node_budget_is_shared_by_all_relaxation_steps(self) -> None:
        # H4 off draws one node per ticket. Stage 0 has 2 rows ({1..6}, {1..5,7}), stage 1 more.
        payload = {"game": "P", "m": 5, "seed": 1, "h4_disjoint": False,
                   "conditions": only(S03={"range": [21, 22]})}
        full = generate(payload)
        self.assertEqual((full.status.value, full.diagnostics.nodes), ("FEASIBLE", 2 + 5))
        self.assertEqual(len(full.relaxation_log), 1)
        cut = self.check_partial({**payload, "node_limit": 6}, 4, False)
        self.assertEqual((cut.diagnostics.nodes, cut.diagnostics.limit_hit), (6, "node_limit"))
        self.assertEqual(cut.applied_conditions["S03"].params["range"], (21, 32))
        self.assertEqual(len(cut.relaxation_log), 1)
        # no budget left for stage 1: the pair of stage 0 with its own conditions and log
        early = self.check_partial({**payload, "node_limit": 2}, 2, False)
        self.assertEqual(early.applied_conditions["S03"].params["range"], (21, 22))
        self.assertEqual((early.relaxation_log, early.diagnostics.feasible_count), ([], 2))

    def test_limit_after_a_proof_keeps_the_proof(self) -> None:
        response = generate({"game": "P", "m": 3, "mode": "strict", "seed": 1,
                             "conditions": only(S05={"big": [6]}, S03={"range": [200, 213]}),
                             "node_limit": 1})
        self.assertEqual(response.diagnostics.proof, 4)
        self.assertIn(response.status.value, ("PARTIAL", "INFEASIBLE"))

    def test_nothing_found_after_a_proof_is_infeasible_even_if_search_was_cut(self) -> None:
        # eight tickets are disproven by their total at once; building the 14 million rows
        # for a smaller count (nothing shared between requests) outlasts the time limit
        response = generate({"game": "L", "m": 8, "mode": "strict", "seed": 1,
                             "conditions": {"S03": {"locked": True, "params": {"range": [95, 95]}}},
                             "time_limit_ms": 100}, shared_bitmaps={})
        self.assertEqual(response.status.value, "INFEASIBLE")
        self.assertEqual((response.diagnostics.proof, response.diagnostics.limit_hit),
                         (4, "time_limit_ms"))
        self.assertTrue(any("smaller ticket counts" in m for m in response.diagnostics.messages))


class RelaxTest(SolvingCase):
    def steps(self, conditions: dict) -> list:
        request = parse_request({"game": "L", "m": 1, "conditions": conditions})
        return list(relaxation_steps(GAMES["L"], request.conditions, DEFAULT_RELAX_SEQUENCE))

    def test_default_sequence_order(self) -> None:
        self.assertEqual(tuple(r.condition for r in DEFAULT_RELAX_SEQUENCE), DEFAULT_RELAX_ORDER)
        self.assertEqual({r.condition: r.steps for r in DEFAULT_RELAX_SEQUENCE},
                         {"S13": 3, "S12": 3, "S11": 3, "S10": 2, "S09": 2, "S08": 3, "S07": 2,
                          "S06": 2, "S14": 2, "S05": 2, "S04": 2, "S02": 2, "S03": 3})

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

    def test_big_set_grows_to_neighbouring_counts(self) -> None:
        def stages(big: list[int]) -> list:
            return [(a.enabled, a.params["big"]) for _, _, a in self.steps(only(S05={"big": big}))]

        self.assertEqual(stages([2, 3, 4]), [(True, (1, 2, 3, 4, 5)), (True, (0, 1, 2, 3, 4, 5, 6)),
                                             (False, (0, 1, 2, 3, 4, 5, 6))])
        self.assertEqual(stages([0]), [(True, (0, 1)), (True, (0, 1, 2)), (False, (0, 1, 2))])
        self.assertEqual(stages([1, 5]), [(True, (0, 1, 2, 4, 5, 6)),
                                          (True, (0, 1, 2, 3, 4, 5, 6)),
                                          (False, (0, 1, 2, 3, 4, 5, 6))])

    def test_hot_cold_ranges_widen_together(self) -> None:
        first = self.steps(only(S06={}))[0][2].params
        self.assertEqual((first["hot_range"], first["cold_range"]), ((0, 4), (0, 3)))

    def test_locked_disabled_and_s01_never_move(self) -> None:
        conditions = locked(only(S01={}, S02={"range": [3, 3]}), "S02")
        self.assertEqual(self.steps(conditions), [])

    def test_relaxes_until_feasible_and_logs(self) -> None:
        payload = {"game": "P", "m": 6, "seed": 9, "conditions": only(S05={"big": [4]})}
        response = generate(payload)
        self.assertEqual(response.status.value, "FEASIBLE")
        (entry,) = response.relaxation_log
        self.assertEqual(entry.condition, "S05")
        self.assertEqual(entry.before["params"]["big"], [4])
        self.assertEqual(entry.after["params"]["big"], [3, 4, 5])
        self.assertIn("proof 3", entry.reason)
        self.assertEqual(verify_tickets(parse_request(payload), response.tickets,
                                        response.applied_conditions), [])
        strict = self.check_partial({**payload, "mode": "strict"}, 4)
        self.assertEqual(strict.relaxation_log, [])

    def test_custom_order_takes_effect(self) -> None:
        payload = {"game": "P", "m": 1, "seed": 1, "conditions": EMPTY}
        default = generate(payload)
        self.assertEqual((default.status.value, default.relaxation_log[0].condition),
                         ("FEASIBLE", "S04"))
        order = ["S03", *[c for c in DEFAULT_RELAX_ORDER if c != "S03"]]
        custom = generate({**payload, "relax_order": order})
        self.assertEqual(custom.status.value, "FEASIBLE")
        self.assertEqual({e.condition for e in custom.relaxation_log}, {"S03"})
        self.assertEqual(custom.applied_conditions["S04"].params["c"], 1)

    def test_locked_condition_is_never_relaxed(self) -> None:
        conditions = locked(only(S05={"big": [4, 5, 6]}, S04={"c": 2}), "S05")
        response = self.check_partial({"game": "P", "m": 6, "conditions": conditions}, 4)
        self.assertEqual(response.applied_conditions["S05"].params["big"], (4, 5, 6))
        self.assertTrue(response.applied_conditions["S05"].enabled)
        # the lock caps the count at 4, which needs no relaxation of S04 at all
        self.assertEqual((response.relaxation_log, response.applied_conditions["S04"].params["c"]),
                         ([], 2))

    def test_suspended_conditions_stay_out_of_the_log(self) -> None:
        conditions = {"S05": {"locked": True, "params": {"big": [6]}},
                      "S03": {"locked": True, "params": {"range": [21, 213]}},
                      "S11": {"params": {"range": [29, 32]}}}
        response = generate({"game": "P", "m": 6, "seed": 1, "conditions": conditions})
        self.assertEqual(response.status.value, "PARTIAL")
        paused = {s.condition for s in response.suspended}
        self.assertEqual(paused, {"S01", "S06", "S07", "S13", "S14"})
        self.assertIn("S11", {e.condition for e in response.relaxation_log})
        self.assertFalse(paused & {e.condition for e in response.relaxation_log})

    def test_all_conditions_locked_out_of_reach(self) -> None:
        conditions = locked({"S05": {"params": {"big": [6]}}}, "S05")
        response = generate({"game": "P", "m": 6, "seed": 1, "conditions": conditions})
        self.assertEqual(response.status.value, "PARTIAL", response.diagnostics.messages)
        self.assertLessEqual(len(response.tickets), 3)


class LeastRelaxedStageTest(SolvingCase):
    """A shortfall returns the earliest relaxation stage holding the largest count."""

    # only numbers above 19 are allowed (at most 3 disjoint tickets); no span reaches 29
    PARTWAY = {"game": "P", "m": 6, "seed": 1, "conditions": locked(only(
        S05={"big": [6]}, S11={"range": [29, 32]}, S02={"range": [0, 6]},
        S03={"range": [21, 213]}), "S05")}

    def test_useless_relaxation_is_not_returned(self) -> None:
        cases = (("L", 8, "S02", {"range": [6, 6]}, 4),
                 ("L", 8, "S03", {"range": [21, 110]}, 5),
                 ("P", 6, "S02", {"range": [5, 5]}, 3))
        for game, m, cid, params, count in cases:
            with self.subTest(game=game, cid=cid, params=params):
                payload = {"game": game, "m": m,
                           "conditions": {cid: {"locked": True, "params": params}}}
                auto = self.check_partial(payload, count)
                self.assertEqual(auto.relaxation_log, [])
                self.assertIsNone(auto.diagnostics.limit_hit)
                strict = self.check_partial({**payload, "mode": "strict"}, count)
                self.assertEqual(auto.applied_conditions, strict.applied_conditions)
                self.assertEqual(auto.diagnostics.feasible_count,
                                 strict.diagnostics.feasible_count)
                self.assertEqual(auto.diagnostics.pass_count_by_condition,
                                 strict.diagnostics.pass_count_by_condition)

    def test_stops_partway_through_the_steps(self) -> None:
        response = self.check_partial(self.PARTWAY, 3)
        self.assertEqual([e.condition for e in response.relaxation_log], ["S11"] * 3)
        self.assertEqual(response.applied_conditions["S11"].params["range"], (14, 37))
        for cid in ("S11", "S02", "S03"):  # none of the later steps (disabling) is kept
            self.assertTrue(response.applied_conditions[cid].enabled, cid)
        self.assertEqual(response.diagnostics.pass_count_by_condition.keys(),
                         {"S02", "S03", "S05", "S11"})
        applied = {k: v.to_dict() for k, v in response.applied_conditions.items()}
        self.assertEqual(response.diagnostics.feasible_count,
                         generate({**self.PARTWAY, "mode": "strict",
                                   "conditions": applied}).diagnostics.feasible_count)

    def test_limit_while_looking_for_an_earlier_stage_is_marked(self) -> None:
        full = self.check_partial(self.PARTWAY, 3)
        response = self.check_partial(
            {**self.PARTWAY, "node_limit": full.diagnostics.nodes - 1}, 3)
        self.assertEqual(response.diagnostics.limit_hit, "node_limit")
        self.assertIn(f"; stopped by node_limit; {api.EARLIER_STAGE_UNCHECKED}; returned 3 of 6",
                      response.shortfall_reason)
        self.assertIn(api.EARLIER_STAGE_UNCHECKED, response.diagnostics.messages)
        self.assertGreater(len(response.relaxation_log), len(full.relaxation_log))
        self.assertEqual(response.relaxation_log[:3], full.relaxation_log)
        self.assertNotIn(api.EARLIER_STAGE_UNCHECKED, full.shortfall_reason)

    def test_no_ticket_at_all_keeps_the_whole_log(self) -> None:
        conditions = locked(only(S05={"big": [6]}, S03={"range": [21, 21]},
                                 S02={"range": [3, 3]}), "S05", "S03")
        response = self.check_infeasible({"game": "P", "m": 2, "conditions": conditions}, 4)
        self.assertEqual([e.condition for e in response.relaxation_log], ["S02"] * 3)
        self.assertFalse(response.applied_conditions["S02"].enabled)


class RefineCapTest(SolvingCase):
    """Looking for fewer relaxation steps has its own short time cap."""

    LOCKED = (("S05", {"big": [5]}, 5), ("S03", {"range": [95, 95]}, 5))

    def payload(self, cid: str, params: dict) -> dict:
        return {"game": "L", "m": 8, "seed": 1,
                "conditions": {cid: {"locked": True, "params": params}}}

    def test_hard_locked_cases_answer_in_seconds(self) -> None:
        for cid, params, count in self.LOCKED:
            with self.subTest(cid=cid):
                start = time.monotonic()
                response = self.check_partial(self.payload(cid, params), count)
                self.assertLess(time.monotonic() - start, 15)     # request limit is 30 s
                self.assertIsNone(response.diagnostics.limit_hit)

    def test_a_second_request_is_served_while_the_first_is_refining(self) -> None:
        refining = threading.Event()
        real = api._Solver._least_relaxed_stage
        first: list[Response] = []

        def signal(solver: object) -> None:
            refining.set()
            real(solver)

        with mock.patch.object(api._Solver, "_least_relaxed_stage", signal):
            worker = threading.Thread(target=lambda: first.append(
                generate(self.payload("S05", {"big": [5]}))))
            worker.start()
            self.assertTrue(refining.wait(20))
            start = time.monotonic()
            second = generate({"game": "L", "m": 5, "seed": 1})
            waited = time.monotonic() - start
            worker.join()
        self.assertEqual((second.status.value, len(second.tickets)), ("FEASIBLE", 5))
        self.assertLess(waited, 15)
        self.assertEqual((first[0].status.value, len(first[0].tickets)), ("PARTIAL", 5))


class StepAsideTest(unittest.TestCase):
    """A long search gives up the process lock so that other requests are served."""

    # eight tickets that all sum to 95: searched until a limit stops it
    HARD = {"game": "L", "m": 8, "mode": "strict", "seed": 1,
            "conditions": {"S03": {"locked": True, "params": {"range": [95, 95]}}}}

    def tearDown(self) -> None:
        self.assertFalse(api._MEMORY_LOCK.locked())
        self.assertFalse(api._ASIDE_SLOT.locked())

    def test_other_requests_are_served_while_a_long_search_goes_on(self) -> None:
        first: list[Response] = []  # nothing patched: the shipped delay and time limit
        worker = threading.Thread(target=lambda: first.append(generate(self.HARD)))
        worker.start()
        try:
            seen = [generate({"game": "L", "m": 5, "seed": 1}) for _ in range(2)]
            still_searching = worker.is_alive()
        finally:
            worker.join()
        self.assertEqual([(r.status.value, len(r.tickets)) for r in seen], [("FEASIBLE", 5)] * 2)
        self.assertTrue(still_searching)
        self.assertEqual(first[0].status.value, "PARTIAL")

    def test_only_one_search_runs_beside_the_holder(self) -> None:
        first, second = api._Turn(), api._Turn()
        soon = lambda: time.monotonic() + 5
        self.assertTrue(first.lock(soon()))
        time.sleep(api.STEP_ASIDE_AFTER_S + 0.05)      # the shipped delay, really waited
        first.between_nodes(1)
        self.assertEqual((first.locked, first.aside), (False, True))
        self.assertTrue(second.lock(soon()))
        time.sleep(api.STEP_ASIDE_AFTER_S + 0.05)
        second.between_nodes(1)
        self.assertEqual((second.locked, second.aside), (True, False))
        self.assertFalse(first.lock(time.monotonic() - 1))  # cannot build meanwhile
        second.close()
        self.assertTrue(first.lock(soon()))
        first.close()


class WideStepAsideTest(unittest.TestCase):
    """A search over as many rows as the default conditions leave also steps aside (T-50).

    Shipped constants, real locks and a real clock; no history and no previous draw.
    """

    # a span of 41 or more: 4,223,364 rows, eight disjoint tickets asked; searched until
    # a limit stops it
    WIDE = {"game": "L", "m": 8, "mode": "strict", "seed": 1,
            "conditions": locked(only(S11={"range": [41, 48]}), "S11")}

    def tearDown(self) -> None:
        self.assertFalse(api._MEMORY_LOCK.locked())
        self.assertFalse(api._ASIDE_SLOT.locked())

    def test_every_default_candidate_set_may_step_aside(self) -> None:
        for game in GAMES:   # without data the history conditions are off: the widest case
            counted = count_passes({"game": game, "m": 1})
            self.assertIsNone(counted.error, game)
            self.assertLessEqual(counted.joint_count, api.STEP_ASIDE_MAX_ROWS, game)

    def test_another_request_is_served_while_a_wide_search_goes_on(self) -> None:
        first: list[Response] = []
        worker = threading.Thread(target=lambda: first.append(
            generate({**self.WIDE, "time_limit_ms": 20_000})))
        worker.start()
        try:
            while worker.is_alive() and not api._MEMORY_LOCK.locked():
                time.sleep(0.01)
            # gives up long before the wide search ends unless that one steps aside
            other = generate({"game": "L", "m": 5, "seed": 1, "time_limit_ms": 12_000})
            still_searching = worker.is_alive()
        finally:
            worker.join()
        self.assertEqual((other.status.value, len(other.tickets)), ("FEASIBLE", 5))
        self.assertTrue(still_searching)
        self.assertEqual(first[0].diagnostics.feasible_count, 4_223_364)

    def held_alone(self) -> tuple[dict, Response]:
        """The wide search with the lock kept, over enough real work to outlast the wait.

        How many nodes that takes depends on the machine, so the node limit doubles until
        the search itself has run three times the shipped delay.
        """
        self.assertTrue(api._ASIDE_SLOT.acquire(blocking=False))
        try:                                 # the one place beside is taken: lock kept
            for nodes in (50_000, 100_000, 200_000, 400_000):
                payload = {**self.WIDE, "node_limit": nodes, "time_limit_ms": 120_000}
                began = time.monotonic()
                held = generate(payload)
                if time.monotonic() - began >= 3 * api.STEP_ASIDE_AFTER_S:
                    return payload, held
        finally:
            api._ASIDE_SLOT.release()
        self.fail("no node limit tried keeps the search past the delay on this machine")

    def test_stepping_aside_changes_nothing_in_the_response(self) -> None:
        payload, held = self.held_alone()    # ends by its node limit
        seen: list[Response] = []
        stepped = False
        worker = threading.Thread(target=lambda: seen.append(generate(payload)))
        worker.start()
        while worker.is_alive():
            stepped = stepped or api._ASIDE_SLOT.locked()
            time.sleep(0.01)
        worker.join()
        self.assertTrue(stepped)
        self.assertEqual(held.diagnostics.limit_hit, "node_limit")
        self.assertEqual(seen[0].to_dict(), held.to_dict())


class MemoryTest(unittest.TestCase):
    """Picking among the rows not yet used, and requests without H4."""

    def test_nth_free_matches_brute_force(self) -> None:
        for chosen in range(1 << 10):  # every set of excluded positions out of ten
            excluded = [i for i in range(10) if chosen >> i & 1]
            free = [i for i in range(10) if i not in excluded]
            self.assertEqual([nth_free(r, excluded) for r in range(len(free))], free)

    def test_without_h4_draws_distinct_rows_without_copying(self) -> None:
        full = np.array_split(_rows(only()), 7)         # views of all C(38,6) rows
        out: list[int] = []
        peak = _traced_peak(lambda: out.extend(_search(50, False).run(full) or []))
        self.assertEqual(len(set(out)), 50)
        self.assertLess(peak, full[0].nbytes // 4)

    def test_without_replacement_exhausts_small_set(self) -> None:
        full = [_rows(only(S03={"range": [22, 23]}))]
        self.assertEqual(len(full[0]), 3)               # {1..5,7}, {1..5,8}, {1..4,6,7}
        self.assertEqual(sorted(_search(3, False).run(full) or []), sorted(map(int, full[0])))
        search = _search(4, False)
        self.assertIsNone(search.run(full))
        self.assertEqual(sorted(search.best), sorted(map(int, full[0])))

    def test_h4_backtracking_does_not_copy_parent(self) -> None:
        # every row holds number 1, so no pair is disjoint and every pick fails
        rows = _rows(only(), required=1)
        self.assertEqual(len(rows), 435_897)            # C(37,5)
        search = _search(2, True, node_limit=40)

        def run() -> None:
            with self.assertRaises(LimitHit):
                search.run([rows])

        self.assertLess(_traced_peak(run), rows.nbytes)
        self.assertEqual(len(search.best), 1)

    def test_pruned_level_still_extends_the_best_set(self) -> None:
        full = [_rows(only(S03={"range": [21, 21]}))]   # one row: {1..6}
        search = _search(3, True)
        self.assertIsNone(search.run(full))
        self.assertEqual(search.best, [0b111111])

    def test_fifty_tickets_without_h4_end_to_end(self) -> None:
        payload = {"game": "L", "m": 50, "seed": 3, "h4_disjoint": False, "conditions": only()}
        response = generate(payload)
        self.assertEqual(response.status.value, "FEASIBLE")
        self.assertEqual(len({t.main for t in response.tickets}), 50)
        self.assertEqual(response.diagnostics.nodes, 50)

    def test_h6_holds_without_h4(self) -> None:
        response = generate({"game": "P", "m": 8, "seed": 3, "h4_disjoint": False,
                             "conditions": only()})
        self.assertEqual(response.status.value, "FEASIBLE")
        self.assertEqual(sorted(t.second or 0 for t in response.tickets), list(range(1, 9)))


class LockWaitTest(unittest.TestCase):
    def test_wait_counts_against_time_limit(self) -> None:
        held = threading.Event()

        def hold() -> None:
            with api._MEMORY_LOCK:                      # the real lock, held for 1.5 s
                held.set()
                time.sleep(1.5)

        other = threading.Thread(target=hold)
        other.start()
        try:
            self.assertTrue(held.wait(5))
            start = time.monotonic()
            response = generate({**LONG, "time_limit_ms": 2_000})
            elapsed = time.monotonic() - start
        finally:
            other.join()
        self.assertEqual(response.diagnostics.limit_hit, "time_limit_ms")
        self.assertNotIn("engine busy with another request", response.diagnostics.messages)
        self.assertGreater(response.diagnostics.nodes, 0)
        self.assertLess(elapsed, 3.0)                   # 3.5 s if the wait were not counted

    def test_busy_engine_returns_unknown(self) -> None:
        with api._MEMORY_LOCK:
            response = generate({"game": "P", "m": 1, "time_limit_ms": 50})
        self.assertEqual(response.status.value, "UNKNOWN")


class VerifierTest(unittest.TestCase):
    """Real generated tickets, then altered or checked against other legal settings."""

    def test_detects_violations(self) -> None:
        payload = {"game": "P", "m": 2, "seed": 1, "conditions": only()}
        request = parse_request(payload)
        run = generate(payload).tickets[0]
        errors = " | ".join(verify_tickets(request, [run, run], request.conditions))
        for expected in ("H4", "H6", "identical"):
            self.assertIn(expected, errors)
        total = sum(run.main)
        other = [t for t in (total - 1, total + 1) if 21 <= t <= 213][0]
        narrow = parse_request({**payload, "conditions": only(S03={"range": [other, other]})})
        self.assertIn("S03", " | ".join(verify_tickets(narrow, [run], narrow.conditions,
                                                       partial=True)))
        altered = dataclasses.replace(run, main=(run.main[0], *run.main[:5]))
        bad = verify_tickets(request, [altered], request.conditions, partial=True)
        self.assertTrue(any("H1-H3" in e for e in bad))

    def test_partial_bounds(self) -> None:
        payload = {"game": "P", "m": 2, "seed": 1, "conditions": only()}
        request = parse_request(payload)
        one, two = generate(payload).tickets
        for tickets, partial, valid in (([], True, False), ([one], True, True),
                                        ([one, two], True, False), ([one], False, False),
                                        ([one, two], False, True)):
            errors = verify_tickets(request, tickets, request.conditions, partial=partial)
            self.assertEqual(not errors, valid, errors)

    def test_suspensions_are_checked_independently(self) -> None:
        payload = {"game": "P", "m": 1, "seed": 1, "conditions": only(S14={"range": [0, 6]})}
        response = generate(payload)
        ticket, off, paused = response.tickets, response.applied_conditions, \
            tuple(response.suspended)

        def verdict(data: dict, applied: dict, stopped: tuple = ()) -> str:
            request = parse_request(data)
            return " | ".join(verify_tickets(request, ticket, applied, suspended=stopped))

        request = parse_request(payload)
        self.assertEqual(verdict(payload, off, paused), "")
        self.assertIn("data are missing", verdict(payload, dict(request.conditions)))
        self.assertIn("changed", verdict({**payload, "mode": "strict"}, off))
        groundless = (*paused, dataclasses.replace(paused[0], condition="S02"))
        self.assertIn("without reason", verdict(payload, off, groundless))
        kept = {**payload, "conditions": locked(payload["conditions"], "S14")}
        self.assertIn("although locked", verdict(kept, off, paused))
        self.assertIn("malformed", verdict(payload, off, paused * 2))

    def test_no_relaxation_allowed_over_capacity(self) -> None:
        payload = {"game": "P", "m": 7, "seed": 1, "conditions": only(S04={"c": 2})}
        request = parse_request(payload)
        relaxed = parse_request({**payload, "conditions": only(S04={"c": 3})})
        errors = verify_tickets(request, generate(payload).tickets[:1], relaxed.conditions,
                                partial=True)
        self.assertEqual(errors, ["S04: changed although not relaxable"])


if __name__ == "__main__":
    unittest.main()

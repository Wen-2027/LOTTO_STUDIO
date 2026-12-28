"""Hard rules, chosen numbers, locks, relax order, budgets and proofs without any draw (T-92).

Inputs are the rules, legal settings, numbers a user may choose and every C(n,6) combination:
no draw record and no previous draw (D-089). Expected values come from the column arithmetic of
test_engine_exhaustive (written from SPEC, shares no code with the engine) and from the searches
below, not from engine predicates or verify_tickets. S01, S06, S07, S13 and S14 need history
and are NOT checked here.
"""
from __future__ import annotations

import unittest
from itertools import combinations
from math import comb

import numpy as np

from test_engine_exhaustive import (FREE, ORDER, POOL, Measures, defaults, every_combination,
                                    holds, key, replay)
from test_engine_support import only

from lotto_studio.engine import count_passes, generate
from lotto_studio.ui.panel import tail_numbers

OFF = only()


def ending_in(n: int, *tails: int) -> list[int]:
    return [x for x in range(1, n + 1) if str(x)[-1] in {str(d) for d in tails}]


def satisfies(main: tuple[int, ...], conditions: dict) -> list[str]:
    """History-free conditions of `conditions` (engine objects) that the ticket breaks."""
    q = Measures(np.array([main], dtype=np.int8))
    return [cid for cid in FREE if conditions[cid].enabled
            and not holds(cid, conditions[cid].to_dict()["params"], q)[0]]


class TicketCase(unittest.TestCase):
    def check_rules(self, payload: dict, response: object) -> None:
        """H1-H7, the chosen numbers and the applied history-free conditions."""
        game, n = payload["game"], POOL[payload["game"]]
        include, exclude = set(payload.get("include", ())), set(payload.get("exclude", ()))
        include2 = set(payload.get("include_second", ()))
        exclude2 = set(payload.get("exclude_second", ()))
        each = payload.get("include_scope") == "each"
        mains = [t.main for t in response.tickets]
        seconds = [t.second for t in response.tickets]
        for main in mains:
            self.assertEqual((len(main), list(main)), (6, sorted(set(main))))
            self.assertTrue(set(main) <= set(range(1, n + 1)) - exclude, main)
            self.assertEqual(satisfies(main, response.applied_conditions), [], main)
            if each:
                self.assertLessEqual(include, set(main))
        self.assertEqual(len(set(mains)), len(mains))
        if payload.get("h4_disjoint", True):
            self.assertEqual(len({x for main in mains for x in main}), 6 * len(mains))
        if game == "P":
            self.assertTrue(set(seconds) <= set(range(1, 9)) - exclude2, seconds)
            if payload.get("h6_second_disjoint", True):
                self.assertEqual(len(set(seconds)), len(seconds))
            if each and include2:
                self.assertEqual(set(seconds), include2)
        else:
            self.assertEqual(seconds, [None] * len(mains))
        if mains and not each:
            self.assertLessEqual(include, {x for main in mains for x in main})
            self.assertLessEqual(include2, set(seconds))

    def run_rules(self, payload: dict, status: str = "FEASIBLE",
                  count: int | None = None) -> object:
        response = generate(payload)
        self.assertEqual((response.status.value, len(response.tickets)),
                         (status, payload["m"] if count is None else count),
                         (payload, response.diagnostics.messages))
        self.check_rules(payload, response)
        return response


class ChosenNumberSpaceTest(unittest.TestCase):
    """|F| with numbers a user includes or excludes, recounted over the whole space."""

    def check(self, game: str, settings: list[dict]) -> None:
        n = POOL[game]
        conditions = [{cid: defaults(game)[cid] for cid in FREE}, {}]
        expected = [[0] * len(settings) for _ in conditions]
        for rows in every_combination(n):
            q = Measures(rows)
            passing = np.ones(len(rows), dtype=bool)
            for cid, params in conditions[0].items():
                passing &= holds(cid, params, q)
            for index, chosen in enumerate(settings):
                keep = np.ones(len(rows), dtype=bool)
                for x in chosen.get("exclude", ()):
                    keep &= (rows != x).all(axis=1)
                if chosen.get("include_scope") == "each":
                    for x in chosen.get("include", ()):
                        keep &= (rows == x).any(axis=1)
                expected[0][index] += int(np.count_nonzero(keep & passing))
                expected[1][index] += int(np.count_nonzero(keep))
        for enabled, counts in zip(conditions, expected):
            payload = {"game": game, "m": 1, "seed": 2, "mode": "strict",
                       "conditions": {**OFF, **{c: {"params": p} for c, p in enabled.items()}}}
            for chosen, count in zip(settings, counts):
                with self.subTest(game=game, chosen=chosen, conditions=len(enabled)):
                    asked = {**payload, **chosen}
                    self.assertEqual(count_passes(asked).joint_count, count)
                    response = generate(asked)
                    if count:
                        self.assertEqual(response.diagnostics.feasible_count, count)
                    self.assertEqual(response.status.value,
                                     "FEASIBLE" if count else "INFEASIBLE")
        for chosen, count in zip(settings, expected[1]):  # the recount has its own witness
            left = POOL[game] - len(chosen.get("exclude", ()))
            held = len(chosen.get("include", ())) if chosen.get("include_scope") == "each" else 0
            self.assertEqual(count, comb(left - held, 6 - held))

    def test_weilicai(self) -> None:
        self.check("P", [{"exclude": [1]}, {"exclude": [38]},
                         {"exclude": ending_in(38, 3)}, {"exclude": ending_in(38, 0, 5)},
                         {"exclude": ending_in(38, 1, 3, 5, 7, 9)},
                         {"include": [7], "include_scope": "each"},
                         {"include": [2, 19, 38], "include_scope": "each"},
                         {"include": [4, 17], "exclude": ending_in(38, 9),
                          "include_scope": "each"},
                         {"include": [4, 17], "exclude": [1, 2]}])

    def test_lotto(self) -> None:
        self.check("L", [{"exclude": ending_in(49, 4, 9)},
                         {"include": [13, 48], "exclude": ending_in(49, 0),
                          "include_scope": "each"}])


class TailTest(TicketCase):
    def test_tail_numbers_for_every_set_of_tails(self) -> None:
        for n in (38, 49):
            for chosen in range(1 << 10):
                tails = [d for d in range(10) if chosen >> d & 1]
                self.assertEqual(tail_numbers(n, tails), ending_in(n, *tails))

    def test_no_ticket_holds_an_excluded_tail(self) -> None:
        for game, m in (("P", 5), ("L", 7)):
            for tail in range(10):
                with self.subTest(game=game, tail=tail):
                    self.run_rules({"game": game, "m": m, "seed": tail,
                                    "exclude": tail_numbers(POOL[game], [tail])})


class ChosenNumberTicketTest(TicketCase):
    def test_every_number_can_be_required_in_every_ticket(self) -> None:
        for x in range(1, 39):
            with self.subTest(x=x):
                self.run_rules({"game": "P", "m": 3, "seed": x, "include": [x],
                                "include_scope": "each", "h4_disjoint": False,
                                "conditions": OFF})

    def test_every_number_can_be_required_or_excluded_once(self) -> None:
        for x in range(1, 39):
            with self.subTest(x=x):
                self.run_rules({"game": "P", "m": 2, "seed": x, "include": [x]})
                self.run_rules({"game": "P", "m": 6, "seed": x, "exclude": [x]})

    def test_second_zone_include_and_exclude(self) -> None:
        for wanted, banned in ((w, b) for w in range(1, 9) for b in range(1, 9) if w != b):
            with self.subTest(wanted=wanted, banned=banned):
                base = {"game": "P", "m": 4, "seed": wanted * 9 + banned, "conditions": OFF,
                        "include_second": [wanted], "exclude_second": [banned]}
                self.run_rules(base)
                self.run_rules({**base, "h6_second_disjoint": False})
                self.run_rules({**base, "include_scope": "each", "h6_second_disjoint": False})

    def test_only_allowed_second_numbers_are_left(self) -> None:
        for keep in range(1, 8):
            with self.subTest(keep=keep):
                banned = list(range(keep + 1, 9))
                self.run_rules({"game": "P", "m": 6, "seed": keep, "exclude_second": banned},
                               "FEASIBLE" if keep >= 6 else "PARTIAL", min(6, keep))
                self.run_rules({"game": "P", "m": 6, "seed": keep, "exclude_second": banned,
                                "h6_second_disjoint": False})

    def test_relaxing_never_moves_a_chosen_number(self) -> None:
        allowed = [1, 2, 3, 4, 5, 6, 8]          # seven numbers: the defaults reject them all
        base = {"game": "P", "m": 1, "seed": 3,
                "exclude": [x for x in range(1, 39) if x not in allowed]}
        for extra in ({}, {"include": [8]}, {"include": [1, 8], "include_scope": "each"}):
            with self.subTest(extra=extra):
                response = self.run_rules({**base, **extra})
                self.assertTrue(response.relaxation_log)
                strict = self.run_rules({**base, **extra, "mode": "strict"}, "INFEASIBLE", 0)
                self.assertEqual(strict.relaxation_log, [])


class LockAndOrderTest(TicketCase):
    """Each history-free condition locked in turn; the log follows the order asked for."""

    # legal values that the other defaults make hard or impossible to meet
    TIGHT = {"S02": {"range": [6, 6]}, "S03": {"range": [21, 38]}, "S04": {"c": 1},
             "S05": {"tau": 19, "big": [6]}, "S08": {"range": [0, 0]}, "S09": {"M": 1},
             "S10": {"u": 2, "v": 4}, "S11": {"range": [5, 5]}, "S12": {"p": 7, "q": 33}}

    def test_a_locked_condition_stays_while_others_move(self) -> None:
        moved = set()
        for cid, params in self.TIGHT.items():
            with self.subTest(cid=cid):
                payload = {"game": "P", "m": 6, "seed": 1,
                           "conditions": {cid: {"locked": True, "params": params}}}
                response = generate(payload)
                self.assertIsNone(response.diagnostics.limit_hit)
                self.check_rules(payload, response)
                final = response.applied_conditions[cid]
                self.assertEqual((final.enabled, final.locked), (True, True))
                self.assertEqual(key(cid, final.to_dict()["params"]), key(cid, params))
                self.assertNotIn(cid, {e.condition for e in response.relaxation_log})
                replay(payload, response)        # every other step is the next one of SPEC 5.3
                moved |= {e.condition for e in response.relaxation_log}
        self.assertTrue(moved)

    def test_strict_and_all_locked_change_nothing(self) -> None:
        conditions = {cid: {"params": params} for cid, params in self.TIGHT.items()}
        for payload in ({"mode": "strict", "conditions": conditions},
                        {"conditions": {c: {**v, "locked": True} for c, v in conditions.items()}}):
            response = generate({"game": "P", "m": 2, "seed": 1, **payload})
            self.assertEqual((response.status.value, response.relaxation_log), ("INFEASIBLE", []))
            self.assertEqual(response.diagnostics.feasible_count, 0)
            for cid, params in self.TIGHT.items():
                final = response.applied_conditions[cid].to_dict()
                self.assertEqual(key(cid, final["params"]), key(cid, params))
                self.assertTrue(final["enabled"])

    def test_the_log_follows_the_requested_order(self) -> None:
        conditions = {"S03": {"params": {"range": [21, 21]}}}    # only {1..6} has this sum
        firsts = set()
        for order in (list(ORDER), list(ORDER)[::-1], list(ORDER[6:] + ORDER[:6]),
                      ["S05", "S03", "S12", "S04", "S02", "S11", "S08", "S10", "S09",
                       "S13", "S07", "S06", "S14"]):
            with self.subTest(order=order):
                payload = {"game": "P", "m": 1, "seed": 1, "conditions": conditions,
                           "relax_order": order}
                response = self.run_rules(payload)
                replay(payload, response)
                firsts.add(response.relaxation_log[0].condition)
        self.assertGreater(len(firsts), 1)


def most_tickets(rows: list[int], target: int, wanted: int, disjoint: bool) -> int:
    """Largest k <= target such that k rows (disjoint or distinct) hold `wanted`; 0 if none."""
    def walk(need: int, start: int, used: int) -> bool:
        if not need:
            return not wanted & ~used
        if (wanted & ~used).bit_count() > 6 * need:
            return False
        for index in range(start, len(rows) - need + 1):
            if disjoint and rows[index] & used:
                continue
            if walk(need - 1, index + 1, used | rows[index]):
                return True
        return False

    return next((k for k in range(target, 0, -1) if walk(k, 0, 0)), 0)


class SmallSpaceProofTest(TicketCase):
    """Settings with few passing rows: the engine's answer against an exhaustive packing."""

    SETTINGS = {
        "P": [{"S03": {"range": [21, 27]}}, {"S03": {"range": [207, 213]}},
              {"S11": {"range": [5, 5]}}, {"S12": {"p": 7, "q": 33}},
              {"S08": {"range": [0, 0]}}, {"S10": {"u": 1, "v": 5}},
              {"S02": {"range": [6, 6]}, "S11": {"range": [5, 12]}},
              {"S04": {"c": 1}, "S03": {"range": [21, 41]}}],
        "L": [{"S03": {"range": [21, 27]}}, {"S03": {"range": [273, 279]}},
              {"S11": {"range": [5, 5]}}, {"S12": {"p": 1, "q": 1}}],
    }
    CHOSEN = [{}, {"include": [1, 38]}, {"include": [3, 8, 13, 18]},
              {"exclude": ending_in(38, 1)}, {"h4_disjoint": False}]

    def reference_rows(self, game: str) -> list[list[tuple[int, ...]]]:
        found: list[list[tuple[int, ...]]] = [[] for _ in self.SETTINGS[game]]
        for rows in every_combination(POOL[game]):
            q = Measures(rows)
            for out, setting in zip(found, self.SETTINGS[game]):
                keep = np.ones(len(rows), dtype=bool)
                for cid, params in setting.items():
                    keep &= holds(cid, params, q)
                out.extend(map(tuple, rows[keep].tolist()))
        return found

    def test_counts_and_verdicts(self) -> None:
        seen = set()
        for game, settings in self.SETTINGS.items():
            for setting, rows in zip(settings, self.reference_rows(game)):
                self.assertLess(len(rows), 200)
                for chosen in self.CHOSEN:
                    disjoint = chosen.get("h4_disjoint", True)
                    wanted = sum(1 << (x - 1) for x in chosen.get("include", ()))
                    masks = [sum(1 << (x - 1) for x in row) for row in rows
                             if not set(row) & set(chosen.get("exclude", ()))]
                    for m in (1, 3, 6):
                        payload = {"game": game, "m": m, "seed": m, "mode": "strict",
                                   "conditions": only(**setting), **chosen}
                        with self.subTest(payload=payload):
                            best = most_tickets(masks, m, wanted, disjoint)
                            response = generate(payload)
                            diag = response.diagnostics
                            self.assertIsNone(diag.limit_hit)
                            self.assertEqual(response.relaxation_log, [])
                            self.check_rules(payload, response)
                            status = ("FEASIBLE" if best == m
                                      else "PARTIAL" if best else "INFEASIBLE")
                            self.assertEqual((response.status.value, len(response.tickets)),
                                             (status, best), diag.messages)
                            if best < m:
                                self.assertIsNotNone(diag.proof)
                                seen.add(diag.proof)
                            if status == "PARTIAL":
                                self.assertTrue(response.shortfall_reason.endswith(
                                    "; proven maximum"), response.shortfall_reason)
        self.assertLessEqual({1, 5}, seen)     # empty set and exhaustive search both reached


class NodeBudgetTest(TicketCase):
    def test_a_budget_is_never_exceeded_and_a_larger_one_never_gives_less(self) -> None:
        payload = {"game": "P", "m": 6, "seed": 1, "mode": "strict",
                   "conditions": only(S08={"range": [0, 0]})}
        full = generate(payload)
        previous, cut = 0, 0
        for limit in range(1, full.diagnostics.nodes + 1):
            with self.subTest(limit=limit):
                response = generate({**payload, "node_limit": limit})
                diag = response.diagnostics
                self.assertLessEqual(diag.nodes, limit)
                self.assertGreaterEqual(len(response.tickets), previous)
                previous = len(response.tickets)
                self.check_rules(payload, response)
                if diag.limit_hit:
                    cut += 1
                    self.assertEqual((diag.limit_hit, diag.proof), ("node_limit", None))
                    self.assertNotEqual(response.status.value, "INFEASIBLE")
        self.assertGreater(cut, 0)
        self.assertEqual(response.tickets, full.tickets)

    def test_a_cut_request_relaxes_no_further_than_what_was_proven(self) -> None:
        payload = {"game": "P", "m": 6, "seed": 1,
                   "conditions": {"S05": {"params": {"big": [6]}}}}
        full = generate(payload)
        self.assertEqual(full.status.value, "FEASIBLE")
        self.assertTrue(full.relaxation_log)
        for limit in range(1, full.diagnostics.nodes):
            with self.subTest(limit=limit):
                response = generate({**payload, "node_limit": limit})
                log = response.relaxation_log
                self.assertEqual(log, full.relaxation_log[:len(log)])
                self.assertLessEqual(response.diagnostics.nodes, limit)
                self.check_rules(payload, response)


class SizeAndDistinctTest(TicketCase):
    def test_hard_rules_over_games_switches_and_seeds(self) -> None:
        cases = (("L", 8, True), ("P", 6, True), ("L", 50, False), ("P", 50, False))
        for game, m, disjoint in cases:
            for seed in (0, 7, 2**32 - 1):
                with self.subTest(game=game, m=m, seed=seed):
                    self.run_rules({"game": game, "m": m, "seed": seed,
                                    "h4_disjoint": disjoint,
                                    "h6_second_disjoint": m <= 8})

    def test_without_h4_every_row_comes_out_once(self) -> None:
        """Without H4 all C(7,6) rows of seven allowed numbers come out once each."""
        allowed = [2, 9, 11, 17, 24, 30, 37]
        response = self.run_rules(
            {"game": "P", "m": 8, "seed": 5, "h4_disjoint": False, "conditions": OFF,
             "exclude": [x for x in range(1, 39) if x not in allowed]}, "PARTIAL", 7)
        self.assertEqual(sorted(t.main for t in response.tickets),
                         list(combinations(allowed, 6)))


if __name__ == "__main__":
    unittest.main()

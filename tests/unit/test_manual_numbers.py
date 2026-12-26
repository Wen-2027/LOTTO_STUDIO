"""SPEC 11: included and excluded numbers. Requests only, no draw data (D-089).

The engine's answers are checked against exact counts and against a brute-force
search of small candidate sets, both independent of the sampler.
"""
from __future__ import annotations

import random
import sys
import unittest
from itertools import combinations
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.domain.conditions import CONDITION_IDS  # noqa: E402
from lotto_studio.domain.models import RequestError, Status, parse_request  # noqa: E402
from lotto_studio.engine import api  # noqa: E402

OFF = {cid: {"enabled": False} for cid in CONDITION_IDS}


def request(game: str = "L", m: int = 5, **more: object) -> dict:
    return {"game": game, "m": m, "seed": 7, "conditions": dict(OFF), **more}


def mains(response: api.Response) -> list[set[int]]:
    return [set(t.main) for t in response.tickets]


def brute(rows: list[frozenset], m: int, wanted: frozenset, disjoint: bool) -> bool:
    """Whether m rows (disjoint or just distinct) hold every wanted number."""
    def walk(start: int, chosen: list[frozenset]) -> bool:
        if len(chosen) == m:
            return wanted <= frozenset().union(*chosen)
        return any(walk(i + 1, [*chosen, rows[i]]) for i in range(start, len(rows))
                   if not (disjoint and any(rows[i] & c for c in chosen)))
    return walk(0, [])


class ContractTest(unittest.TestCase):
    def test_bad_choices_are_invalid(self) -> None:
        for bad in ({"include": [0]}, {"exclude": [50]}, {"include": [1, 1]},
                    {"include": [3], "exclude": [3]}, {"include_scope": "all"},
                    {"include_second": [1]}, {"include": 5}):
            with self.subTest(bad=bad), self.assertRaises(RequestError):
                parse_request(request(**bad))
        with self.assertRaises(RequestError):
            parse_request(request("P", include_second=[2], exclude_second=[2]))

    def test_nothing_chosen_is_the_old_engine_version(self) -> None:
        plain = api.generate(request(include=[], exclude=[]))
        self.assertEqual(plain.rng_version, api.RNG_VERSION)
        self.assertEqual(api.generate(request()).tickets, plain.tickets)
        self.assertEqual(api.generate(request(exclude=[1])).rng_version, api.RNG_VERSION_MANUAL)


class MainZoneTest(unittest.TestCase):
    def test_excluded_numbers_leave_the_candidate_set(self) -> None:
        response = api.generate(request(m=8, exclude=[49]))
        self.assertEqual(response.status, Status.FEASIBLE)
        self.assertEqual(response.diagnostics.feasible_count, comb(48, 6))
        self.assertNotIn(49, set().union(*mains(response)))
        self.assertEqual(api.count_passes(request(exclude=[49])).joint_count, comb(48, 6))

    def test_set_scope_covers_between_the_tickets(self) -> None:
        for seed in range(20):
            with self.subTest(seed=seed):
                wanted = set(random.Random(seed).sample(range(1, 50), 1 + seed % 9))
                for disjoint in (True, False):
                    response = api.generate(request(
                        include=sorted(wanted), seed=seed, h4_disjoint=disjoint))
                    self.assertEqual(response.status, Status.FEASIBLE)
                    self.assertLessEqual(wanted, set().union(*mains(response)))
                    self.assertEqual(len({t.main for t in response.tickets}), 5)

    def test_each_scope(self) -> None:
        response = api.generate(request(include=[3, 9], include_scope="each", h4_disjoint=False))
        self.assertEqual(response.status, Status.FEASIBLE)
        self.assertTrue(all({3, 9} <= t for t in mains(response)))
        self.assertEqual(response.diagnostics.feasible_count, comb(47, 4))
        capped = api.generate(request(include=[3], include_scope="each"))
        self.assertEqual((capped.status, len(capped.tickets)), (Status.PARTIAL, 1))
        self.assertIn(3, capped.tickets[0].main)

    def test_more_numbers_than_the_tickets_hold_gives_nothing(self) -> None:
        for more in ({"m": 8, "exclude": [1, 2], "include": list(range(3, 47))},
                     {"m": 1, "include": list(range(1, 8))},
                     {"include": list(range(1, 8)), "include_scope": "each"},
                     {"exclude": list(range(1, 45))}):
            with self.subTest(more=sorted(more)):
                response = api.generate(request(**more))
                self.assertEqual((response.status, response.tickets, response.diagnostics.proof),
                                 (Status.INFEASIBLE, [], 2))

    def test_a_number_no_combination_holds_is_proven_and_relaxable(self) -> None:
        all_even = {**OFF, "S02": {"enabled": True, "params": {"range": [0, 0]}}}
        strict = api.generate(request(include=[1], mode="strict", conditions=all_even))
        self.assertEqual((strict.status, strict.tickets), (Status.INFEASIBLE, []))
        relaxed = api.generate(request(include=[1], conditions=all_even))
        self.assertEqual(relaxed.status, Status.FEASIBLE)
        self.assertIn(1, set().union(*mains(relaxed)))
        self.assertEqual({e.condition for e in relaxed.relaxation_log}, {"S02"})

    def test_included_numbers_count_against_the_bounds(self) -> None:
        """Required 1 to 12 and banned 30 to 49: four tickets reach 360 in total at most, not 4 x 95."""
        window = {**OFF, "S03": {"enabled": True, "params": {"range": [95, 200]}}}
        more = dict(m=4, include=list(range(1, 13)), exclude=list(range(30, 50)), conditions=window)
        strict = api.generate(request(mode="strict", **more))
        self.assertEqual((strict.status, strict.diagnostics.proof, strict.diagnostics.limit_hit),
                         (Status.INFEASIBLE, 4, None))
        relaxed = api.generate(request(**more))
        self.assertEqual(relaxed.status, Status.FEASIBLE)
        self.assertEqual({e.condition for e in relaxed.relaxation_log}, {"S03"})

    def test_more_included_than_the_best_row_allows_is_proven_at_once(self) -> None:
        """L-A07 PR 180 P2: with the defaults one ticket holds at most 3 of 1..7."""
        asked = {**request(m=2, include=list(range(1, 8)), mode="strict"), "conditions": {}}
        strict = api.generate(asked)
        self.assertEqual((strict.status.value, len(strict.tickets)), ("INFEASIBLE", 0))
        self.assertIn("one ticket holds at most 3 of the included numbers",
                      " ".join(strict.diagnostics.messages))
        relaxed = api.generate({**asked, "mode": "auto_relax"})
        self.assertEqual((relaxed.status.value, len(relaxed.tickets)), ("FEASIBLE", 2))
        self.assertTrue(relaxed.relaxation_log)
        self.assertLessEqual(set(range(1, 8)), set().union(*mains(relaxed)))

    def test_answers_match_brute_force(self) -> None:
        for seed in range(60):
            draw = random.Random(seed)
            left = sorted(draw.sample(range(1, 50), 13))
            conditions = {**OFF, "S04": {"enabled": True, "params": {"c": 1}}}
            rows = [frozenset(r) for r in combinations(left, 6)
                    if all(b - a > 1 for a, b in zip(r, r[1:]))]
            m, disjoint = draw.choice((1, 2)), draw.random() < 0.7
            wanted = frozenset(draw.sample(left, draw.randint(1, 6 * m)))
            response = api.generate(request(
                m=m, mode="strict", seed=seed, h4_disjoint=disjoint, conditions=conditions,
                exclude=sorted(set(range(1, 50)) - set(left)), include=sorted(wanted)))
            with self.subTest(seed=seed):
                possible = bool(rows) and brute(rows, m, wanted, disjoint)
                self.assertEqual(response.status is Status.FEASIBLE, possible,
                                 response.diagnostics.messages)
                if response.tickets:
                    self.assertLessEqual(wanted, set().union(*mains(response)))


class SecondZoneTest(unittest.TestCase):
    def test_included_and_excluded(self) -> None:
        for seed in range(20):
            with self.subTest(seed=seed):
                response = api.generate(request("P", seed=seed, include_second=[2, 5],
                                                exclude_second=[8]))
                seconds = [t.second for t in response.tickets]
                self.assertEqual(response.status, Status.FEASIBLE)
                self.assertTrue({2, 5} <= set(seconds) and 8 not in seconds)
                self.assertEqual(len(set(seconds)), 5)

    def test_capacity_and_each_scope(self) -> None:
        few = api.generate(request("P", exclude_second=[1, 2, 3, 4, 5]))
        self.assertEqual((few.status, len(few.tickets)), (Status.PARTIAL, 3))
        none = api.generate(request("P", exclude_second=list(range(1, 9))))
        self.assertEqual((none.status, none.tickets), (Status.INFEASIBLE, []))
        same = api.generate(request("P", include_second=[4], include_scope="each",
                                    h6_second_disjoint=False))
        self.assertEqual([t.second for t in same.tickets], [4] * 5)
        one = api.generate(request("P", include_second=[4], include_scope="each"))
        self.assertEqual((one.status, [t.second for t in one.tickets]), (Status.PARTIAL, [4]))
        short = api.generate(request("P", m=3, include_second=[1, 2, 3, 4]))
        self.assertEqual((short.status, short.tickets), (Status.INFEASIBLE, []))


if __name__ == "__main__":
    unittest.main()

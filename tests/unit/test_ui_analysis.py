"""Measured values shown beside the settings, held to the engine's own predicates.

No history and no previous draw (D-086): only the conditions that need neither are compared,
on combinations read off the whole space (D-089).
"""
from __future__ import annotations

import sys
import unittest
from itertools import combinations
from pathlib import Path
from typing import Any, Mapping

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.domain.games import GAMES  # noqa: E402
from lotto_studio.domain.models import parse_request  # noqa: E402
from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.engine.combos import iter_chunks, to_masks  # noqa: E402
from lotto_studio.engine.context import build_context  # noqa: E402
from lotto_studio.engine.filters import build_predicate  # noqa: E402
from lotto_studio.engine.sampler import HISTORY_FREE  # noqa: E402
from lotto_studio.ui import analysis  # noqa: E402


def allowed(cid: str, p: Mapping[str, Any], value: tuple[int, ...]) -> bool:
    """SPEC 1.2 applied to the measured value."""
    def inside(x: int, name: str = "range") -> bool:
        return p[name][0] <= x <= p[name][1]

    return {
        "S04": lambda: value[0] <= p["c"], "S05": lambda: value[0] in p["big"],
        "S06": lambda: inside(value[0], "hot_range") and inside(value[1], "cold_range"),
        "S09": lambda: value[0] <= p["M"],
        "S10": lambda: value[0] <= p["u"] and value[1] >= p["v"],
        "S12": lambda: value[0] >= p["p"] and value[1] <= p["q"],
        "S13": lambda: value[0] <= p["cmax"],
    }.get(cid, lambda: inside(value[0]))()


class MeasureTest(unittest.TestCase):
    def test_values_agree_on_an_exact_slice_of_the_space(self) -> None:
        """Every 997th combination of the whole space, default parameters, no history."""
        for code, game in GAMES.items():
            seen: dict[str, set[bool]] = {cid: set() for cid in sorted(HISTORY_FREE)}
            request = parse_request({"game": code, "m": 1})
            ctx = build_context(request)
            chunk = np.concatenate(list(iter_chunks(game.n)))[::997]
            masks = to_masks(chunk)
            mains = [tuple(row) for row in chunk.tolist()]
            for cid in seen:
                condition = request.conditions[cid]
                engine = build_predicate(cid, condition, ctx)(chunk, masks).tolist()
                mine = [allowed(cid, condition.params,
                                analysis.measure(cid, condition.params, m, ctx)) for m in mains]
                self.assertEqual(mine, engine, (code, cid, condition.params))
                seen[cid] |= set(engine)
            for cid, outcomes in seen.items():
                self.assertEqual(outcomes, {True, False}, cid)  # both sides were exercised


class AnalyseTest(unittest.TestCase):
    def test_states_and_values_of_a_relaxed_result(self) -> None:
        payload = {"game": "P", "m": 2, "seed": 5, "conditions": {
            "S03": {"params": {"range": [21, 21]}}, "S08": {"enabled": False}}}
        response = generate(payload)
        self.assertTrue(response.relaxation_log)
        found = analysis.analyse(payload, response)
        assert found is not None
        states = {c.condition: c.state for c in found.checks}
        self.assertEqual({k for k, v in states.items() if v == analysis.SUSPENDED},
                         {s.condition for s in response.suspended})
        self.assertEqual(states["S08"], analysis.OFF)
        self.assertEqual(states["S03"], analysis.RELAXED)
        relaxed = {e.condition for e in response.relaxation_log}
        self.assertEqual({k for k, v in states.items()
                          if v in (analysis.RELAXED, analysis.RELAXED_OFF)}, relaxed)
        for check in found.checks:
            with self.subTest(check.condition):
                self.assertEqual(check.actual is None,
                                 check.state in (analysis.SUSPENDED, analysis.OFF))
                if check.passed is not None:  # what the engine returned meets what it applied
                    self.assertEqual(check.passed, (True,) * len(response.tickets))
        sums = next(c.actual for c in found.checks if c.condition == "S03")
        self.assertEqual(sums, tuple(str(sum(t.main)) for t in response.tickets))

    def test_nothing_to_analyse_without_tickets(self) -> None:
        payload = {"game": "P", "m": 3, "mode": "strict",
                   "conditions": {"S03": {"params": {"range": [200, 213]}}}}
        self.assertIsNone(analysis.analyse(payload, generate(payload)))

    def test_coverage_counts_shared_numbers(self) -> None:
        """Real tickets of one request, counted again here."""
        tickets = generate({"game": "P", "m": 8, "seed": 1, "h4_disjoint": False}).tickets
        cover = analysis.coverage(tickets, 38)
        mains = [set(t.main) for t in tickets]
        self.assertEqual(cover.covered, len(set().union(*mains)))
        self.assertEqual(sum(cover.counts.values()), sum(len(m) for m in mains))
        for x, owners in cover.owners.items():
            self.assertEqual(owners, tuple(i for i, m in enumerate(mains, 1) if x in m))
        self.assertEqual({(a, b): shared for shared, a, b in cover.pairs},
                         {(a, b): len(mains[a - 1] & mains[b - 1])
                          for a, b in combinations(range(1, len(mains) + 1), 2)})


if __name__ == "__main__":
    unittest.main()

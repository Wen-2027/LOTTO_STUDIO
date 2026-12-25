"""Measured values shown beside the settings, held to the engine's own predicates.

All draws are abstract: made by a seeded generator, not draw records.
"""
from __future__ import annotations

import sys
import unittest
from itertools import combinations
from pathlib import Path
from typing import Any, Mapping
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.domain.conditions import CONDITION_IDS, param_bounds  # noqa: E402
from lotto_studio.domain.games import GAMES, PICK  # noqa: E402
from lotto_studio.domain.models import Ticket, parse_request  # noqa: E402
from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.engine.context import build_context  # noqa: E402
from lotto_studio.engine.filters import build_predicate, mask_of  # noqa: E402
from lotto_studio.ui import analysis, charts  # noqa: E402


def draws(rng: np.random.Generator, n: int, periods: int) -> list[dict[str, Any]]:
    return [{"period": f"{t:09d}", "date": "2000-01-01", "extra": None,
             "main": sorted((rng.choice(n, PICK, replace=False) + 1).tolist())}
            for t in range(1, periods + 1)]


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


def random_params(rng: np.random.Generator, game: Any, cid: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, (low, high) in param_bounds(game, cid).items():
        if name == "W":
            out[name] = int(rng.integers(50, 120))
        elif name == "cmax":
            out[name] = int(rng.integers(0, 6))
        elif name == "theta":
            out[name] = int(rng.integers(1, 20))
        elif name in ("hot_n", "cold_n"):
            out[name] = int(rng.integers(1, game.n // 2))
        elif name == "big":
            out[name] = sorted(rng.choice(PICK + 1, 3, replace=False).tolist())
        elif name.endswith("range"):
            out[name] = sorted(rng.integers(low, high + 1, 2).tolist())
        else:
            out[name] = int(rng.integers(low, high + 1))
    return out


class MeasureTest(unittest.TestCase):
    def test_values_agree_with_the_engine_on_every_condition(self) -> None:
        rng = np.random.default_rng(20261225)
        for code, game in GAMES.items():
            history = draws(rng, game.n, 200)
            seen: dict[str, set[bool]] = {cid: set() for cid in CONDITION_IDS if cid != "S01"}
            for _ in range(25):
                conditions = {cid: {"params": random_params(rng, game, cid)} for cid in seen}
                request = parse_request({"game": code, "m": 1, "history": history,
                                         "conditions": conditions})
                ctx = build_context(request)
                # clustered tickets as well, so that runs, tails and small spans occur
                mains = [tuple(sorted((rng.choice(span, PICK, replace=False) + 1).tolist()))
                         for span in (8, 14, 24, game.n, game.n, game.n)]
                chunk = np.array(mains, dtype=np.int16)
                masks = np.array([mask_of(row) for row in chunk], dtype=np.uint64)
                for cid in seen:
                    condition = request.conditions[cid]
                    engine = build_predicate(cid, condition, ctx)(chunk, masks).tolist()
                    mine = [allowed(cid, condition.params,
                                    analysis.measure(cid, condition.params, m, ctx)) for m in mains]
                    self.assertEqual(mine, engine, (code, cid, condition.params, mains))
                    seen[cid] |= set(engine)
            for cid, outcomes in seen.items():
                self.assertEqual(outcomes, {True, False}, cid)  # both sides were exercised

    def test_weighted_numbers_are_counted_apart(self) -> None:
        request = parse_request({"game": "L", "m": 1, "previous_draw": {"main": [10, 20, 30, 40, 41, 49]},
                                 "conditions": {"S01": {"params": {"r": 1}}}})
        ctx = build_context(request)
        self.assertEqual(analysis.measure("S01", {}, (9, 10, 11, 20, 25, 42), ctx), (3, 2))


class BoardTest(unittest.TestCase):
    def test_every_row_keeps_its_height_after_the_padding_streamlit_adds(self) -> None:
        # The second zone has one row: without the allowance its numbers were cut in half.
        for numbers, rows in ((8, 1), (38, 4), (49, 5)):
            with self.subTest(numbers=numbers), mock.patch.object(charts.st, "vega_lite_chart") as draw:
                charts.board({x: {"fill": "#000000", "ink": "#ffffff", "note": "1"}
                              for x in range(1, numbers + 1)}, (), "")
                self.assertGreaterEqual((draw.call_args[0][0]["height"] - 20) / rows, 40)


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
        tickets = [Ticket((1, 2, 3, 4, 5, 6), 1), Ticket((5, 6, 7, 8, 9, 10), 1),
                   Ticket((6, 7, 20, 21, 22, 23), 2)]
        cover = analysis.coverage(tickets, 38)
        self.assertEqual((cover.covered, cover.repeated, cover.second), (14, 3, (1, 2)))
        self.assertEqual((cover.owners[6], cover.counts[38]), ((1, 2, 3), 0))
        self.assertEqual(cover.pairs, ((2, 1, 2), (2, 2, 3), (1, 1, 3)))
        self.assertEqual(sum(cover.counts.values()),
                         sum(len(t.main) for t in tickets))
        self.assertEqual(len(cover.pairs), len(list(combinations(tickets, 2))))


if __name__ == "__main__":
    unittest.main()

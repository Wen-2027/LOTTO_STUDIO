"""T-111: S01, S06, S07, S13 and S14 where no draw is needed (SPEC 1.2, 1.3, 5.3; D-089).

Inputs are the rules, legal and just-illegal parameters, candidate combinations (not draws),
exhaustive counting and the empty-data state. What only runs over a history or a previous
draw is pinned as code structure (STATIC: it shows what is written, not that it behaves)
and stays unverified until it is run on real data.

Covered elsewhere and not repeated: S07's rules and figures (test_indicators_static), the
defaults, suspension and locks without data (test_engine_contract), the relax steps from the
default parameters (test_engine_exhaustive), the research ratios (test_condition_ratio).
"""
from __future__ import annotations

import ast
import sys
import unittest
from math import comb
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.backtest import condition_ratio  # noqa: E402
from lotto_studio.domain.conditions import (Condition, RequestError,  # noqa: E402
                                            default_conditions)
from lotto_studio.domain.games import GAMES  # noqa: E402
from lotto_studio.domain.models import parse_request  # noqa: E402
from lotto_studio.engine import context, sampler  # noqa: E402
from lotto_studio.engine.combos import iter_blocks  # noqa: E402
from lotto_studio.engine.context import build_context  # noqa: E402
from lotto_studio.engine.filters import build_predicate, mask_of  # noqa: E402
from lotto_studio.engine.relax import DEFAULT_RELAX_SEQUENCE, relaxation_steps  # noqa: E402
from lotto_studio.engine.verify import _lacks_data, _passes  # noqa: E402

N = {"L": 49, "P": 38}  # SPEC 0


def asked(game: str, cid: str, **params: object) -> Condition:
    return parse_request({"game": game, "m": 1,
                          "conditions": {cid: {"params": params}}}).conditions[cid]


class ParameterRangeTests(unittest.TestCase):
    """SPEC 1.2's legal ranges, typed from the text: both ends pass, one past them does not."""

    def check(self, game: str, cid: str, legal: list[dict], illegal: list[dict]) -> None:
        for params in legal:
            with self.subTest(game=game, cid=cid, legal=params):
                got = asked(game, cid, **params).params
                for key, value in params.items():
                    self.assertEqual(got[key], tuple(value) if isinstance(value, list)
                                     else value)
        for params in illegal:
            with self.subTest(game=game, cid=cid, illegal=params), \
                    self.assertRaises(RequestError):
                asked(game, cid, **params)

    def ranges(self, game: str, cid: str, key: str) -> None:
        self.check(game, cid, [{key: [0, 0]}, {key: [6, 6]}, {key: [0, 6]}],
                   [{key: [-1, 6]}, {key: [0, 7]}, {key: [3, 2]}])

    def test_s01(self) -> None:
        for game in N:
            self.check(game, "S01", [{"r": 1}, {"r": 5}, {"beta": 0}, {"beta": 4},
                                     {"beta_prev": 0}, {"beta_prev": 4}],
                       [{"r": 0}, {"r": 6}, {"beta": -0.5}, {"beta": 4.5},
                        {"beta_prev": -0.5}, {"beta_prev": 4.5}])

    def test_s06(self) -> None:
        for game, n in N.items():
            self.check(game, "S06",
                       [{"W": 0}, {"W": 10}, {"W": 5000}, {"hot_n": 1, "cold_n": n - 1},
                        {"hot_n": n - 1, "cold_n": 1}],
                       [{"W": -1}, {"W": 1}, {"W": 9}, {"W": 5001}, {"hot_n": 0},
                        {"cold_n": 0}, {"hot_n": n}, {"hot_n": 2, "cold_n": n - 1},
                        {"hot_n": n - 1, "cold_n": 2}])
            self.ranges(game, "S06", "hot_range")
            self.ranges(game, "S06", "cold_range")

    def test_s13_and_s14(self) -> None:
        for game in N:
            self.check(game, "S13", [{"W": 50}, {"W": 2000}, {"W": 50, "cmax": 0},
                                     {"W": 50, "cmax": 50}, {"W": 2000, "cmax": 2000}],
                       [{"W": 49}, {"W": 2001}, {"cmax": -1}, {"W": 50, "cmax": 51}])
            self.ranges(game, "S14", "range")


class DataNeedTests(unittest.TestCase):
    def test_periods_needed_for_every_legal_window(self) -> None:
        """S06 needs W periods (20 for the full history), S13 needs W (SPEC 1.2)."""
        needs = {"S06": {0: 20, **{w: w for w in range(10, 5001)}},
                 "S13": {w: w for w in range(50, 2001)}}
        for game in N:
            base = parse_request({"game": game, "m": 1})  # no history, no previous draw
            for cid, table in needs.items():
                wrong = []
                for window, need in table.items():
                    request = parse_request(
                        {"game": game, "m": 1, "conditions": {cid: {"params": {"W": window}}}})
                    if context.data_gaps(request)[cid] \
                            != f"needs {need} periods of history, got 0" \
                            or not _lacks_data(cid, request.conditions[cid].params, request):
                        wrong.append(window)
                self.assertEqual(wrong, [], (game, cid))
            for cid in ("S01", "S14"):
                self.assertEqual(context.data_gaps(base)[cid], "previous draw missing")
                self.assertTrue(_lacks_data(cid, base.conditions[cid].params, base))


class WeightTableTests(unittest.TestCase):
    def test_a_ticket_weighs_the_product_of_its_numbers(self) -> None:
        """SPEC 1.3: k neighbours and j repeats weigh (1+beta)^k (1+beta_prev)^j; no number
        is both. The table is read with no previous draw, so it holds rules only."""
        for game in N:
            request = parse_request({"game": game, "m": 1})
            ctx = build_context(request)
            for beta in (0, 0.5, 1, 4):
                for beta_prev in (0, 0.5, 1, 4):
                    conditions = {**request.conditions,
                                  "S01": asked(game, "S01", beta=beta, beta_prev=beta_prev)}
                    weights, lookup, near, repeat = sampler._buckets(conditions, ctx)
                    self.assertEqual((int(near), int(repeat)), (0, 0))
                    self.assertEqual(len(weights), len(set(weights)))
                    for k in range(7):
                        for j in range(7 - k):
                            self.assertEqual(weights[lookup[7 * k + j]],
                                             (1 + beta) ** k * (1 + beta_prev) ** j)
                    if not beta and not beta_prev:
                        self.assertEqual(weights, [1.0])  # uniform over F
                    off = {**conditions, "S01": Condition(False, False,
                                                          conditions["S01"].params)}
                    self.assertEqual(sampler._buckets(off, ctx)[0], [1.0])

    def test_s01_is_no_filter(self) -> None:
        for game in N:
            request = parse_request({"game": game, "m": 1})
            with self.assertRaises(ValueError):
                build_predicate("S01", request.conditions["S01"], build_context(request))
            self.assertTrue(_passes("S01", request.conditions["S01"].params,
                                    (1, 2, 3, 4, 5, 6), request))


class HotColdTests(unittest.TestCase):
    def test_equal_counts_and_recency_rank_by_number(self) -> None:
        """The empty-data state (the product suspends S06 there): every count and gap is
        equal, so the last tie-break decides, and the filter is left with category sizes
        only. Its count over all C(n,6) must equal the closed form."""
        for game, n in N.items():
            request = parse_request({"game": game, "m": 1})
            ctx = build_context(request)
            params = request.conditions["S06"].params
            hot, cold = list(range(1, 10)), list(range(n - 13, n + 1))
            self.assertEqual(np.flatnonzero(ctx.hot).tolist(), hot)
            self.assertEqual(np.flatnonzero(ctx.cold).tolist(), cold)
            bounds = (((0, 3), (0, 2)), ((0, 4), (0, 3)), ((2, 2), (1, 1)))
            tests = [build_predicate("S06", Condition(True, False, {
                **params, "hot_range": h, "cold_range": c}), ctx) for h, c in bounds]
            passed, sample, seen = [0] * len(bounds), [], []
            for rows, masks in iter_blocks(n):
                kept = [test(rows, masks) for test in tests]
                passed = [total + int(np.count_nonzero(k)) for total, k in zip(passed, kept)]
                sample.extend(map(tuple, rows[::997].tolist()))
                seen.extend(kept[0][::997].tolist())
            for count, (h, c) in zip(passed, bounds):
                self.assertEqual(count / comb(n, 6),
                                 condition_ratio.share_of_two(n, 9, 14, h, c))
            differ = sum(_passes("S06", params, a, request) != b for a, b in zip(sample, seen))
            self.assertEqual(differ, 0, game)  # the independent checker, on a thin sample
            self.assertEqual({True, False}, set(seen))


class RelaxClampTests(unittest.TestCase):
    """SPEC 5.3 where a step meets the end of its range; not reached from the defaults."""

    def steps(self, game: str, cid: str, **params: object) -> list[tuple[bool, dict]]:
        conditions = {c: Condition(c == cid, False, v.params)
                      for c, v in default_conditions(GAMES[game]).items()}
        conditions[cid] = asked(game, cid, **params)
        return [(after.enabled, dict(after.params)) for _, _, after in
                relaxation_steps(GAMES[game], conditions, DEFAULT_RELAX_SEQUENCE)]

    def test_s13_stops_at_its_window(self) -> None:
        for game in N:
            self.assertEqual(self.steps(game, "S13", W=50, cmax=49),
                             [(True, {"W": 50, "cmax": 50}), (False, {"W": 50, "cmax": 50})])
            self.assertEqual(self.steps(game, "S13", W=50, cmax=50),
                             [(False, {"W": 50, "cmax": 50})])

    def test_ranges_at_their_ends_are_only_switched_off(self) -> None:
        for game in N:
            for cid, params in (("S06", {"hot_range": [0, 6], "cold_range": [0, 6]}),
                                ("S14", {"range": [0, 6]}), ("S14", {"range": [6, 6]})):
                got = self.steps(game, cid, **params)
                self.assertEqual([enabled for enabled, _ in got], [False], (cid, params))
            # S14 widens upwards only
            self.assertEqual([p["range"] for _, p in self.steps(game, "S14", range=[3, 4])],
                             [(3, 5), (3, 6), (3, 6)])


def written(source: str, function: str, code: str) -> bool:
    """Whether ``code`` (one statement or expression) stands in ``function``, as a tree."""
    body = next(node for node in ast.walk(ast.parse(source))
                if isinstance(node, ast.FunctionDef) and node.name == function)
    want = ast.parse(code).body[0]
    wanted = ast.dump(want.value if isinstance(want, ast.Expr) else want)
    return any(ast.dump(node) == wanted for node in ast.walk(body))


def read(path: str) -> str:
    return (ROOT / "src/lotto_studio" / path).read_text("utf-8")


class SourceTests(unittest.TestCase):
    """STATIC: the lines that only run over a history, as SPEC 1.2 and 1.3 put them."""

    LINES = (
        # S01: N is within r of a previous number and not itself one; D is that draw
        ("engine/context.py", "build_context", "previous = request.previous_main or ()"),
        ("engine/context.py", "build_context", 'r = int(conds["S01"].params["r"])'),
        ("engine/context.py", "build_context",
         "neighbours = [x for x in range(1, n + 1) "
         "if x not in previous and any(1 <= abs(x - d) <= r for d in previous)]"),
        ("engine/sampler.py", "build",
         "bucket = lookup.take(np.bitwise_count(selected & near) * np.uint8(PICK + 1) "
         '+ np.bitwise_count(selected & repeat), mode="clip")'),
        # S06: counts in the last W (0: all), then recency over all history, then number
        ("engine/context.py", "data_gaps",
         'needs["S06"] = S06_MIN_FULL_PERIODS if window == S06_FULL_HISTORY else window'),
        ("engine/context.py", "data_gaps", 'needs["S13"] = int(conds["S13"].params["W"])'),
        ("engine/context.py", "data_gaps",
         'gaps.update((cid, f"needs {need} periods of history, got {have}") '
         "for cid, need in needs.items() if have < need)"),
        ("engine/context.py", "build_context",
         "recent = incidence if window == S06_FULL_HISTORY else incidence[-window:]"),
        ("engine/context.py", "build_context", "freq = recent.sum(axis=0)"),
        ("engine/context.py", "build_context",
         "order = numbers[np.lexsort((numbers, gap[1:], -freq[1:]))]"),
        ("engine/context.py", "build_context",
         'hot, cold = order[:int(p["hot_n"])].tolist(), order[-int(p["cold_n"]):].tolist()'),
        ("engine/verify.py", "_passes",
         'window = request.history[-p["W"]:] if p["W"] else request.history'),
        ("engine/verify.py", "_passes",
         "ranked = sorted(range(1, request.game.n + 1), "
         "key=lambda x: (-freq[x], _gap(request, x), x))"),
        # S13: pairs in the last W periods, no pair above cmax
        ("engine/context.py", "build_context",
         'recent = incidence[-int(conds["S13"].params["W"]):]'),
        ("engine/context.py", "build_context", "pairs = recent.T @ recent"),
        ("engine/filters.py", "_row_predicate",
         '_cooccurrence(ctx.pair_counts > p["cmax"])'),
        ("engine/filters.py", "_cooccurrence",
         "partners = np.array([0] + [int(mask_of(np.flatnonzero(bad[i, 1:]) + 1)) "
         "& ~(1 << (i - 1)) for i in range(1, len(bad))], dtype=np.uint64)"),
        ("engine/verify.py", "_passes",
         'recent = [set(d.main) for d in request.history[-p["W"]:]]'),
        ("engine/verify.py", "_passes",
         'return all(sum(i in d and j in d for d in recent) <= p["cmax"] '
         "for i, j in combinations(a, 2))"),
        # S14: how many of the previous draw the ticket holds
        ("engine/filters.py", "_row_predicate", 'counted(category(ctx.previous), p["range"])'),
        ("engine/verify.py", "_passes", "previous = set(_previous(request) or ())"),
        ("engine/verify.py", "_passes", "inside(len(set(a) & previous))"),
    )

    def test_the_lines_are_there(self) -> None:
        for path, function, code in self.LINES:
            with self.subTest(path=path, code=code):
                self.assertTrue(written(read(path), function, code))

    def test_the_check_notices_a_changed_line(self) -> None:
        for path, function, code, old, new in (
                ("engine/context.py", "build_context", self.LINES[2][2],
                 "1 <= abs(x - d) <= r", "abs(x - d) <= r"),
                ("engine/verify.py", "_passes", self.LINES[-1][2],
                 "inside(len(set(a) & previous))", "inside(len(set(a) - previous))")):
            source = read(path)
            self.assertEqual(source.count(old), 1)
            self.assertFalse(written(source.replace(old, new), function, code))

    def test_the_special_number_takes_no_part(self) -> None:
        """SPEC 1.2 (Q7): these conditions never read a draw's special / second number."""
        for path in ("engine/context.py", "engine/filters.py", "engine/verify.py",
                     "engine/sampler.py", "engine/proofs.py"):
            with self.subTest(path=path):
                self.assertEqual(reads_extra(read(path)), 0)
        self.assertEqual(reads_extra(read("engine/context.py").replace(
            "[d.main for d in request.history]", "[d.extra for d in request.history]")), 1)


def reads_extra(source: str) -> int:
    return sum(isinstance(n, ast.Attribute) and n.attr == "extra"
               or isinstance(n, ast.Constant) and n.value == "extra"
               for n in ast.walk(ast.parse(source)))


if __name__ == "__main__":
    unittest.main()

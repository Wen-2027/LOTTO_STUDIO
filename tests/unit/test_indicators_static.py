"""T-95: S07 and S09 against SPEC 1.2 and ARCHITECTURE 6.8, without any draw (D-089).

Inputs are the rules, legal parameters, candidate combinations (not draws), exhaustive
counting and the empty-data state. What only runs over a history is pinned here as code
structure (STATIC: it shows what is written, not that it behaves) and is compared on real
data by scripts/indicator_check.py on the Owner's computer.
Derivation: S07_S09.md (T-95), linked from the D-089 register.
"""
from __future__ import annotations

import ast
import contextlib
import io
import math
import sys
import tempfile
import unittest
from dataclasses import replace
from itertools import product
from math import comb
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts"):
    sys.path.insert(0, str(ROOT / extra))

import indicator_check  # noqa: E402

from lotto_studio.backtest import condition_ratio, features  # noqa: E402
from lotto_studio.data import draws  # noqa: E402
from lotto_studio.domain.conditions import Condition  # noqa: E402
from lotto_studio.domain.models import parse_request  # noqa: E402
from lotto_studio.engine import context  # noqa: E402
from lotto_studio.engine.context import build_context  # noqa: E402
from lotto_studio.engine.filters import build_predicate, mask_of  # noqa: E402
from lotto_studio.engine.verify import _lacks_data, _passes  # noqa: E402
from lotto_studio.ui.analysis import measure  # noqa: E402

POOL = {"L": 49, "P": 38}
# S09: how many of the C(n,6) tickets pass M = 1..5
S09_PASS = {"L": (2_887_500, 12_695_100, 13_939_860, 13_983_420, 13_983_816),
            "P": (620_032, 2_552_128, 2_756_193, 2_760_681, 2_760_681)}


def classes(game: str):
    """Every way six numbers can spread over the ten last digits:
    (count per digit, one candidate combination of that kind, how many there are)."""
    groups = [[x for x in range(1, POOL[game] + 1) if str(x)[-1] == str(d)] for d in range(10)]
    for counts in product(*(range(min(len(g), 6) + 1) for g in groups[:-1])):
        last = 6 - sum(counts)
        if not 0 <= last <= len(groups[-1]):
            continue
        counts = (*counts, last)
        main = tuple(sorted(x for group, j in zip(groups, counts) for x in group[:j]))
        yield counts, main, math.prod(comb(len(g), j) for g, j in zip(groups, counts))


class TailTests(unittest.TestCase):
    def test_every_kind_of_ticket_and_the_exact_counts(self) -> None:
        """S09 depends on a ticket only through its count per last digit, so one candidate of
        each kind, weighted by how many there are, stands for the whole space. The engine
        filter itself is also run over every ticket in test_engine_exhaustive."""
        for game, n in POOL.items():
            kinds = list(classes(game))
            passing, law = [0] * 5, {}
            for counts, main, ways in kinds:
                key = (sum(c > 0 for c in counts), max(counts))
                law[key] = law.get(key, 0) + ways
                for limit in indicator_check.LIMITS:
                    passing[limit - 1] += ways * (max(counts) <= limit)
                self.assertEqual(tuple(indicator_check.digits_of(main)), counts)
                self.assertEqual(features.tail_counts(game, main), counts)
            self.assertEqual(sum(ways for _, _, ways in kinds), comb(n, 6))
            self.assertEqual(tuple(passing), S09_PASS[game])
            table = features.tail_law(game)
            self.assertEqual({(k, m): int(table[k, m]) for k in range(7) for m in range(7)
                              if table[k, m]}, law)

            request = parse_request({"game": game, "m": 1})  # no history, no previous draw
            ctx = build_context(request, {cid: replace(c, enabled=cid == "S09")
                                          for cid, c in request.conditions.items()})
            rows = np.array([main for _, main, _ in kinds], dtype=np.int16)
            masks = np.array([mask_of(row) for row in rows], dtype=np.uint64)
            for limit in indicator_check.LIMITS:
                condition = Condition(True, False, {"M": limit})
                want = [max(counts) <= limit for counts, _, _ in kinds]
                self.assert_same(
                    build_predicate("S09", condition, ctx)(rows, masks).tolist(), want)
                self.assert_same([_passes("S09", condition.params, main, request)
                                  for _, main, _ in kinds], want)
            self.assert_same([measure("S09", {}, main, ctx) for _, main, _ in kinds],
                             [(max(counts),) for counts, _, _ in kinds])

    def assert_same(self, got: list, want: list) -> None:
        """Counts the differences: the diff assertEqual draws of two long lists takes hours."""
        self.assertEqual(len(got), len(want))
        self.assertEqual(sum(a != b for a, b in zip(got, want)), 0)

    def test_the_registered_share_of_s09_is_the_exact_count(self) -> None:
        for game, n in POOL.items():
            share = condition_ratio.fixed_shares(game, condition_ratio.request_for(game))["S09"]
            self.assertEqual(share, S09_PASS[game][1] / comb(n, 6))


class MissingTests(unittest.TestCase):
    def test_data_needed_is_the_larger_of_50_and_theta(self) -> None:
        self.assertEqual(context.S07_MIN_PERIODS, 50)
        for game in POOL:
            for theta in range(1, 201):
                request = parse_request(
                    {"game": game, "m": 1,
                     "conditions": {"S07": {"params": {"theta": theta}}}})
                self.assertEqual(context.data_gaps(request)["S07"],
                                 f"needs {max(50, theta)} periods of history, got 0")
                self.assertTrue(_lacks_data(
                    "S07", request.conditions["S07"].params, request))

    def test_the_number_of_missing_picked_is_hypergeometric(self) -> None:
        for n in POOL.values():
            for k in range(n + 1):
                chances = [condition_ratio.share_of(n, k, (h, h)) for h in range(7)]
                self.assertAlmostEqual(math.fsum(chances), 1.0, places=12)
                self.assertAlmostEqual(math.fsum(h * c for h, c in enumerate(chances)),
                                       6 * k / n, places=12)
                for lo, hi in indicator_check.RANGES:
                    self.assertAlmostEqual(condition_ratio.share_of(n, k, (lo, hi)),
                                           math.fsum(chances[lo:hi + 1]), places=12)

    def test_the_two_expectations_of_a_short_window(self) -> None:
        """ARCHITECTURE gives no window formula. features.window_mean_gap is the pooled
        figure E[total length] / E[number of gaps]. The expected value of one number's own
        mean (given that it has a gap) is another one: (T-k)/(k+1) over k >= 2 appearances."""
        for game, n in POOL.items():
            p = 6 / n
            for periods in (3, 6, 10, 20, 50, 100):
                chance = [comb(periods, k) * p ** k * (1 - p) ** (periods - k)
                          for k in range(periods + 1)]
                own = [(periods - k) / (k + 1) for k in range(periods + 1)]
                some = range(2, periods + 1)
                pooled = (math.fsum(chance[k] * (k - 1) * own[k] for k in some)
                          / math.fsum(chance[k] * (k - 1) for k in some))
                self.assertAlmostEqual(features.window_mean_gap(game, periods), pooled, places=9)
                each = (math.fsum(chance[k] * own[k] for k in some)
                        / math.fsum(chance[k] for k in some))
                if periods <= 10:  # every appearance pattern of one number
                    total = weight = 0.0
                    for pattern in product((0, 1), repeat=periods):
                        at = [t for t, hit in enumerate(pattern) if hit]
                        if len(at) >= 2:
                            w = p ** len(at) * (1 - p) ** (periods - len(at))
                            total += w * (at[-1] - at[0] - len(at) + 1) / (len(at) - 1)
                            weight += w
                    self.assertAlmostEqual(each, total / weight, places=9)
                self.assertAlmostEqual(features.number_mean_gap(game, periods), each, places=9)
                if periods >= 6:  # recorded difference, not a rounding one
                    self.assertGreater(each - pooled, 0.05)
            self.assertIsNone(features.number_mean_gap(game, 1))
            self.assertEqual(f"{features.number_mean_gap(game, 2):.2f}", "0.00")
            self.assertAlmostEqual(features.number_mean_gap(game, 200_000),
                                   features.mean_gap(game), places=2)


def written(path: str, function: str, code: str) -> bool:
    """Whether ``code`` (one statement or expression) stands in ``function``, as a tree."""
    tree = ast.parse((ROOT / "src/lotto_studio" / path).read_text("utf-8"))
    body = next(node for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef) and node.name == function)
    want = ast.parse(code).body[0]
    wanted = ast.dump(want.value if isinstance(want, ast.Expr) else want)
    return any(ast.dump(node) == wanted for node in ast.walk(body))


class SourceTests(unittest.TestCase):
    """STATIC: the lines that only run over a history, as SPEC 1.2 and ARCH 6.8 put them."""

    LINES = (
        ("engine/context.py", "build_context",
         "gap = np.where(seen, incidence[::-1].argmax(axis=0), total)"),
        ("engine/context.py", "build_context", "missing = gap >= theta"),
        ("engine/context.py", "data_gaps",
         'needs["S07"] = max(S07_MIN_PERIODS, int(conds["S07"].params["theta"]))'),
        ("engine/filters.py", "_row_predicate", 'counted(category(ctx.missing), p["range"])'),
        ("engine/verify.py", "_gap", "return len(request.history)"),
        ("engine/verify.py", "_passes",
         'inside(sum(_gap(request, x) >= p["theta"] for x in a))'),
        ("stats/main.py", "main_statistics", "gap = np.argmax(drawn[::-1], axis=0)"),
        ("backtest/features.py", "gap_summary", "between = np.diff(at) - 1"),
        ("backtest/features.py", "gap_summary",
         "current = int(periods - 1 - at[-1]) if len(at) else periods"),
        ("backtest/features.py", "gap_summary", "1 - (1 - p) ** (current + 1)"),
        ("backtest/features.py", "gap_summary", "current / mean_gap(game)"),
        ("backtest/features.py", "drawn_gaps", "out.append(t - 1 - last[row])"),
    )

    def test_the_lines_are_there(self) -> None:
        for path, function, code in self.LINES:
            with self.subTest(path=path, code=code):
                self.assertTrue(written(path, function, code))
        self.assertFalse(written("engine/context.py", "build_context", "missing = gap > theta"))


class ToolTests(unittest.TestCase):
    """scripts/indicator_check.py where no draw is needed; the rest runs only on real data."""

    def test_the_state_before_any_draw_agrees(self) -> None:
        for game in POOL:
            tally = indicator_check.Tally()
            indicator_check.check_segment(tally, game, [])
            indicator_check.check_combination(tally, game, (), (1, 2, 3, 4, 5, 6))
            self.assertEqual(+tally.failed, {})
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertTrue(indicator_check.report(game, tally))
            self.assertIn(f"{game} S07 引擎篩選: PASS", out.getvalue())

    def test_a_disagreement_is_reported_as_one(self) -> None:
        tally = indicator_check.Tally()
        tally("項目", False)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertFalse(indicator_check.report("L", tally))
        self.assertEqual(out.getvalue(), "L 項目: FAIL  比對=1  不符=1\n")

    def test_all_agree_is_said_only_when_both_games_were_compared(self) -> None:
        self.assertEqual(indicator_check.verdict(True, []), ("總結：全部相符", 0))
        self.assertEqual(indicator_check.verdict(False, []), ("總結：有不符", 1))
        for game in POOL:
            for good, code in ((True, 3), (False, 1)):
                line, got = indicator_check.verdict(good, [game])
                self.assertEqual(got, code)
                self.assertNotIn("全部相符", line)
                self.assertIn(f"（{game} 沒有資料，未核對）", line)

    def test_no_data_is_not_a_pass(self) -> None:
        with tempfile.TemporaryDirectory() as folder, \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(indicator_check.main(["--data-dir", folder]), 3)
            (Path(folder) / "observations").mkdir()
            for game in POOL:
                (Path(folder) / "observations" / f"draws_{game}.csv").write_text(
                    ",".join(draws.CANONICAL) + "\n", "utf-8")
            self.assertEqual(indicator_check.main(["--data-dir", folder]), 3)
            self.assertNotIn("PASS", out.getvalue())


if __name__ == "__main__":
    unittest.main()

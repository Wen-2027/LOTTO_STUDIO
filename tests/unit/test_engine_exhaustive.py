"""History-independent selection conditions against a second implementation, whole space (T-50).

The reference here is written from SPEC 0, 1 and 5.3 as plain column arithmetic. It shares no
code with engine.combos, engine.filters, engine.relax or engine.verify. Its only inputs are the
rules, legal parameter values and every C(n,6) combination: no draw record and no previous draw
(D-089). Conditions that need history (S01, S06, S07, S13, S14) are NOT checked here.
"""
from __future__ import annotations

import time
import unittest
from itertools import combinations
from math import comb
from typing import Iterator

import numpy as np

from test_engine_support import DATA_CONDITIONS, locked

from lotto_studio.domain import GAMES, parse_request
from lotto_studio.engine import DEFAULT_RELAX_SEQUENCE, count_passes, generate, verify_tickets
from lotto_studio.engine.combos import iter_blocks
from lotto_studio.engine.context import build_context
from lotto_studio.engine.filters import build_predicate
from lotto_studio.engine.relax import relaxation_steps
from lotto_studio.engine.sampler import CandidateBuilder

# SPEC 0, 1.2, 1.4: typed from the text, not read from the code
POOL = {"L": 49, "P": 38}
TAU = {"L": 24, "P": 19}
SUM_DEFAULT = {"L": [110, 190], "P": [85, 150]}
DEFAULT_JOINT = {"L": 6_674_396, "P": 1_302_965}
ORDER = ("S13", "S12", "S11", "S10", "S09", "S08", "S07", "S06", "S14", "S05", "S04", "S02",
         "S03")
FREE = ("S02", "S03", "S04", "S05", "S08", "S09", "S10", "S11", "S12")


def largest_sum(n: int) -> int:
    return sum(range(n - 5, n + 1))


def defaults(game: str) -> dict[str, dict]:
    n = POOL[game]
    return {"S02": {"range": [2, 4]}, "S03": {"range": SUM_DEFAULT[game]}, "S04": {"c": 2},
            "S05": {"tau": TAU[game], "big": [2, 3, 4]}, "S08": {"range": [6, 10]},
            "S09": {"M": 2}, "S10": {"u": 3, "v": 3}, "S11": {"range": [20, n - 1]},
            "S12": {"p": 1, "q": 25},
            "S06": {"W": 50, "hot_n": 9, "cold_n": 14, "hot_range": [0, 3], "cold_range": [0, 2]},
            "S07": {"theta": 10, "range": [0, 3]}, "S13": {"W": 500, "cmax": 12 if game == "L"
                                                           else 18},
            "S14": {"range": [0, 2]}}


def spec_relaxed(game: str, cid: str, params: dict) -> list[tuple[bool, dict]]:
    """SPEC 5.3: the effective (enabled, params) steps of one condition."""
    n = POOL[game]

    def clip(x: int, lo: int, hi: int) -> int:
        return max(lo, min(hi, x))

    def both(key: str, p: dict, step: int, lo: int, hi: int) -> dict:
        return {key: [clip(p[key][0] - step, lo, hi), clip(p[key][1] + step, lo, hi)]}

    moves = {
        "S02": (2, lambda p: both("range", p, 1, 0, 6)),
        "S03": (3, lambda p: both("range", p, 10, 21, largest_sum(n))),
        "S04": (2, lambda p: {"c": clip(p["c"] + 1, 1, 6)}),
        "S05": (2, lambda p: {"big": sorted({k + d for k in p["big"] for d in (-1, 0, 1)
                                             if 0 <= k + d <= 6})}),
        "S06": (2, lambda p: {**both("hot_range", p, 1, 0, 6), **both("cold_range", p, 1, 0, 6)}),
        "S07": (2, lambda p: both("range", p, 1, 0, 6)),
        "S08": (3, lambda p: both("range", p, 1, 0, 10)),
        "S09": (2, lambda p: {"M": clip(p["M"] + 1, 1, 5)}),
        "S10": (2, lambda p: {"u": clip(p["u"] + 1, 1, 6), "v": clip(p["v"] - 1, 1, 5)}),
        "S11": (3, lambda p: both("range", p, 5, 5, n - 1)),
        "S12": (3, lambda p: {"p": clip(p["p"] - 1, 1, 8), "q": clip(p["q"] + 5, 1, n - 5)}),
        "S13": (3, lambda p: {"cmax": clip(p["cmax"] + 2, 0, p["W"])}),
        "S14": (2, lambda p: {"range": [p["range"][0], clip(p["range"][1] + 1, 0, 6)]}),
    }
    count, move = moves[cid]
    out: list[tuple[bool, dict]] = []
    for _ in range(count):
        wider = {**params, **move(params)}
        if wider != params:
            out.append((True, wider))
            params = wider
    return [*out, (False, params)]


# ---------------------------------------------------------------- reference over the space

def every_combination(n: int) -> Iterator[np.ndarray]:
    """All ascending 6-subsets of 1..n in lexicographic order, one first number at a time."""
    for first in range(1, n - 4):
        rows = np.full((1, 6), 0, dtype=np.int8)
        rows[0, 0] = first
        for column in range(1, 6):
            counts = (n - 5 + column) - rows[:, column - 1].astype(np.intp)
            rows = np.repeat(rows, counts, axis=0)
            offset = np.arange(len(rows)) - np.repeat(np.cumsum(counts) - counts, counts)
            rows[:, column] = rows[:, column - 1] + 1 + offset
        yield rows


def engine_and_reference(n: int) -> Iterator[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """(engine block, engine masks, the reference rows at the same positions)."""
    source = every_combination(n)
    held = np.empty((0, 6), dtype=np.int8)
    for block, masks in iter_blocks(n):
        parts, have = [held], len(held)
        while have < len(block):
            parts.append(next(source))
            have += len(parts[-1])
        held = np.concatenate(parts)
        yield block, masks, held[:len(block)]
        held = held[len(block):].copy()
    if len(held) or next(source, None) is not None:
        raise AssertionError("the engine enumerated fewer combinations than the reference")


class Measures:
    """The quantity each condition is defined on (SPEC 1.2), computed when first asked for."""

    def __init__(self, rows: np.ndarray) -> None:
        self.rows = rows
        self._known: dict[object, np.ndarray] = {}

    def __call__(self, name: object) -> np.ndarray:
        if name not in self._known:
            self._known[name] = self._compute(name)
        return self._known[name]

    def _compute(self, name: object) -> np.ndarray:
        rows = self.rows
        columns = [rows[:, i] for i in range(6)]
        if name == "odd":
            return sum((c % 2 == 1).astype(np.int8) for c in columns)
        if name == "sum":
            return rows.sum(axis=1, dtype=np.int16)
        if name == "run":
            run = np.ones(len(rows), dtype=np.int8)
            best = run.copy()
            for before, after in zip(columns, columns[1:]):
                run = np.where(after - before == 1, run + 1, 1).astype(np.int8)
                best = np.maximum(best, run)
            return best
        if name == "ac":   # distinct values among the 15 differences, minus 5
            table = np.stack([b - a for a, b in combinations(columns, 2)], axis=1)
            table.sort(axis=1)
            return (table[:, 1:] != table[:, :-1]).sum(axis=1, dtype=np.int8) + 1 - 5
        if name == "tail":
            last = [c % 10 for c in columns]
            return np.maximum.reduce([sum((a == b).astype(np.int8) for b in last) for a in last])
        if name in ("section_max", "sections"):
            n_in = [sum(((c >= lo) & (c <= hi)).astype(np.int8) for c in columns)
                    for lo, hi in ((1, 10), (11, 20), (21, 30), (31, 40), (41, 49))]
            self._known["section_max"] = np.maximum.reduce(n_in)
            self._known["sections"] = sum((x > 0).astype(np.int8) for x in n_in)
            return self._known[name]
        if name == "span":
            return columns[5] - columns[0]
        if name in ("gap_min", "gap_max"):
            gaps = [b - a for a, b in zip(columns, columns[1:])]
            self._known["gap_min"] = np.minimum.reduce(gaps)
            self._known["gap_max"] = np.maximum.reduce(gaps)
            return self._known[name]
        kind, tau = name  # type: ignore[misc]
        assert kind == "big"
        return sum((c > tau).astype(np.int8) for c in columns)


def holds(cid: str, p: dict, q: Measures) -> np.ndarray:
    def inside(values: np.ndarray) -> np.ndarray:
        lo, hi = p["range"]
        return (values >= lo) & (values <= hi)

    if cid == "S02":
        return inside(q("odd"))
    if cid == "S03":
        return inside(q("sum"))
    if cid == "S04":
        return q("run") <= p["c"]
    if cid == "S05":
        return np.isin(q(("big", p["tau"])), p["big"])
    if cid == "S08":
        return inside(q("ac"))
    if cid == "S09":
        return q("tail") <= p["M"]
    if cid == "S10":
        return (q("section_max") <= p["u"]) & (q("sections") >= p["v"])
    if cid == "S11":
        return inside(q("span"))
    if cid == "S12":
        return (q("gap_min") >= p["p"]) & (q("gap_max") <= p["q"])
    raise AssertionError(f"no reference for {cid}")


def key(cid: str, params: dict) -> tuple:
    return cid, tuple((k, tuple(v) if isinstance(v, list) else v)
                      for k, v in sorted(params.items()))


def cases(game: str) -> list[tuple[str, dict]]:
    """Defaults, boundaries of the legal ranges (SPEC 1.2) and every value relaxing reaches."""
    n, top, base = POOL[game], largest_sum(POOL[game]), defaults(game)
    out = [(cid, base[cid]) for cid in FREE]
    out += [("S02", {"range": r}) for r in ([0, 0], [6, 6], [0, 6])]
    out += [("S03", {"range": r}) for r in ([21, 21], [top, top], [21, top])]
    out += [("S04", {"c": c}) for c in range(1, 7)]
    out += [("S05", {"tau": tau, "big": big}) for tau in (1, TAU[game], n - 1)
            for big in ([2, 3, 4], [0], [6], list(range(7)))]
    out += [("S08", {"range": r}) for r in ([0, 0], [10, 10], [0, 10])]
    out += [("S09", {"M": m}) for m in range(1, 6)]
    out += [("S10", {"u": u, "v": v}) for u in range(1, 7) for v in range(1, 6)]
    out += [("S11", {"range": r}) for r in ([5, 5], [n - 1, n - 1], [5, n - 1])]
    out += [("S12", {"p": p, "q": q}) for p in (1, 8) for q in (1, n - 5)]
    out += [(cid, params) for cid in FREE
            for enabled, params in spec_relaxed(game, cid, base[cid]) if enabled]
    return list({key(cid, p): (cid, p) for cid, p in out}.values())


def closed_forms(game: str) -> dict[tuple, int]:
    """Counts known by combinatorics, so the reference is not its own only witness."""
    n, top = POOL[game], largest_sum(POOL[game])
    odd, tau = (n + 1) // 2, TAU[game]
    out = {key("S03", {"range": [21, 21]}): 1, key("S03", {"range": [top, top]}): 1,
           key("S03", {"range": [21, top]}): comb(n, 6),
           key("S04", {"c": 1}): comb(n - 5, 6), key("S04", {"c": 6}): comb(n, 6),
           key("S08", {"range": [0, 10]}): comb(n, 6), key("S09", {"M": 5}): comb(n, 6),
           key("S11", {"range": [5, 5]}): n - 5, key("S11", {"range": [5, n - 1]}): comb(n, 6),
           key("S11", {"range": [n - 1, n - 1]}): comb(n - 2, 4),
           key("S12", {"p": 1, "q": 1}): n - 5, key("S12", {"p": 1, "q": n - 5}): comb(n, 6),
           key("S12", {"p": 8, "q": n - 5}): comb(n - 35, 6)}
    for lo, hi in ([0, 0], [6, 6], [0, 6], [2, 4]):
        out[key("S02", {"range": [lo, hi]})] = sum(
            comb(odd, k) * comb(n - odd, 6 - k) for k in range(lo, hi + 1))
    for big in ([2, 3, 4], [0], [6], list(range(7))):
        out[key("S05", {"tau": tau, "big": big})] = sum(
            comb(n - tau, k) * comb(tau, 6 - k) for k in big)
    return out


def chain_of_stages(game: str) -> list[dict[str, dict]]:
    """Enabled history-independent conditions after 0, 1, 2 ... default relaxation steps."""
    stage = {cid: defaults(game)[cid] for cid in FREE}
    out = [dict(stage)]
    for cid in (c for c in ORDER if c in FREE):
        for enabled, params in spec_relaxed(game, cid, stage[cid]):
            if enabled:
                stage[cid] = params
            else:
                del stage[cid]
            out.append(dict(stage))
    return out


class WholeSpaceTest(unittest.TestCase):
    """Every filter, on the engine's own enumeration, row by row against the reference."""

    def check(self, game: str) -> None:
        n = POOL[game]
        ctx = build_context(parse_request({"game": game, "m": 1}))  # no history at all
        todo = cases(game)
        predicates = []
        for cid, params in todo:
            condition = parse_request({"game": game, "m": 1,
                                       "conditions": {cid: {"params": params}}}).conditions[cid]
            predicates.append(build_predicate(cid, condition, ctx))
        passed = [0] * len(todo)
        wrong: dict[tuple, tuple[int, list]] = {}
        stages = chain_of_stages(game)
        stage_bits: list[list[np.ndarray]] = [[] for _ in stages]
        seen = 0
        for block, masks, rows in engine_and_reference(n):
            seen += len(rows)
            self.assertTrue(np.array_equal(block, rows), "enumeration differs (H1-H3)")
            expected_masks = np.zeros(len(rows), dtype=np.uint64)
            for i in range(6):
                expected_masks |= np.left_shift(np.uint64(1), (rows[:, i] - 1).astype(np.uint64))
            self.assertTrue(np.array_equal(masks, expected_masks))
            q = Measures(rows)
            truth: dict[tuple, np.ndarray] = {}
            for index, ((cid, params), predicate) in enumerate(zip(todo, predicates)):
                want = truth[key(cid, params)] = holds(cid, params, q)
                got = predicate(block, masks)
                passed[index] += int(np.count_nonzero(want))
                differs = got != want
                if differs.any():
                    name = key(cid, params)
                    count, example = wrong.get(name, (0, rows[differs][0].tolist()))
                    wrong[name] = count + int(differs.sum()), example
            for bits, stage in zip(stage_bits, stages):
                joint = np.ones(len(rows), dtype=bool)
                for cid, params in stage.items():
                    joint &= truth[key(cid, params)]
                bits.append(np.packbits(joint))
        self.assertEqual(seen, comb(n, 6))
        self.assertEqual(wrong, {}, "{case: (differing rows, first one)}")
        counts = {key(cid, params): count for (cid, params), count in zip(todo, passed)}
        forms = closed_forms(game)
        self.assertEqual({k: counts[k] for k in forms}, forms)
        self.check_stages(game, ctx, stages, stage_bits, counts)

    def check_stages(self, game: str, ctx: object, stages: list, stage_bits: list,
                     counts: dict) -> None:
        """F of each default relaxation stage, built as the solver builds it."""
        request = parse_request({"game": game, "m": 1, "conditions": {
            cid: {"enabled": False} for cid in DATA_CONDITIONS}})
        conditions = dict(request.conditions)
        engine_stages = [dict(conditions)]
        for cid, _, after in relaxation_steps(request.game, request.conditions,
                                              DEFAULT_RELAX_SEQUENCE):
            conditions[cid] = after
            engine_stages.append(dict(conditions))
        self.assertEqual(len(engine_stages), len(stages))
        builder = CandidateBuilder(ctx)  # one builder across stages, as in one request
        sizes = []
        for stage, applied, bits in zip(stages, engine_stages, stage_bits):
            self.assertEqual(
                {key(c, v.to_dict()["params"]) for c, v in applied.items() if v.enabled},
                {key(c, p) for c, p in stage.items()})
            built = builder.build(applied, time.monotonic() + 300)
            self.assertEqual(len(built.bits), len(bits))
            self.assertTrue(all(np.array_equal(a, b) for a, b in zip(built.bits, bits)), stage)
            self.assertEqual(built.counts, {c: counts[key(c, p)] for c, p in stage.items()})
            sizes.append(sum(int(np.bitwise_count(b).sum()) for b in bits))
            self.assertEqual([len(a) for a in built.buckets], [sizes[-1]])
        self.assertEqual((sizes[0], sizes[-1]), (DEFAULT_JOINT[game], comb(POOL[game], 6)))

    def test_weilicai(self) -> None:
        self.check("P")

    def test_lotto(self) -> None:
        self.check("L")


class SpecRelaxTableTest(unittest.TestCase):
    """The engine's steps for all 13 relaxable conditions against SPEC 5.3 (parameters only)."""

    def test_default_parameters(self) -> None:
        for game in ("L", "P"):
            request = parse_request({"game": game, "m": 1})
            got = [(cid, after.enabled, after.to_dict()["params"]) for cid, _, after in
                   relaxation_steps(GAMES[game], request.conditions, DEFAULT_RELAX_SEQUENCE)]
            want = [(cid, enabled, params) for cid in ORDER
                    for enabled, params in spec_relaxed(game, cid, defaults(game)[cid])]
            with self.subTest(game=game):
                self.assertEqual(got, want)


# ---------------------------------------------------------------- whole requests

def only_params(cid: str, params: dict) -> dict:
    return {cid: {"params": params}}


SEEDS = (0, 1, 2**32 - 1)
# (payload, expected status, expected number of tickets)
REQUESTS: list[tuple[dict, str, int]] = [
    *[({"game": "P", "m": m, "seed": s}, "FEASIBLE", m) for m in (1, 5, 6) for s in SEEDS],
    *[({"game": "L", "m": m, "seed": s}, "FEASIBLE", m) for m in (1, 5, 8) for s in SEEDS[::2]],
    ({"game": "L", "m": 9, "seed": 1}, "PARTIAL", 8),
    ({"game": "P", "m": 7, "seed": 1}, "PARTIAL", 6),
    ({"game": "P", "m": 8, "seed": 1, "h4_disjoint": False}, "FEASIBLE", 8),
    ({"game": "P", "m": 50, "seed": 1, "h4_disjoint": False, "h6_second_disjoint": False},
     "FEASIBLE", 50),
    ({"game": "L", "m": 50, "seed": 1, "h4_disjoint": False}, "FEASIBLE", 50),
    ({"game": "P", "m": 6, "seed": 1, "h6_second_disjoint": False}, "FEASIBLE", 6),
    # legal but tight: the engine has to relax
    ({"game": "P", "m": 6, "seed": 1, "conditions": only_params("S05", {"big": [6]})},
     "FEASIBLE", 6),
    ({"game": "L", "m": 8, "seed": 1, "conditions": only_params("S02", {"range": [6, 6]})},
     "FEASIBLE", 8),
    ({"game": "P", "m": 1, "seed": 1, "conditions": only_params("S03", {"range": [21, 21]})},
     "FEASIBLE", 1),
    ({"game": "P", "m": 1, "seed": 1, "conditions": only_params("S10", {"v": 5})},
     "FEASIBLE", 1),
    ({"game": "P", "m": 1, "seed": 1, "conditions": only_params("S12", {"p": 8})},
     "FEASIBLE", 1),
    ({"game": "P", "m": 1, "seed": 1, "conditions": only_params("S03", {"range": [21, 21]}),
      "relax_order": list(reversed(ORDER))}, "FEASIBLE", 1),
    # two tickets cannot have sums this low / this high (SPEC 5.2 proof 4)
    *[({"game": "P", "m": 2, "seed": 1, "conditions": only_params("S03", {"range": r})},
       "FEASIBLE", 2) for r in ([21, 38], [200, 213])],
    # strict and locked: nothing may move
    ({"game": "P", "m": 6, "seed": 1, "mode": "strict",
      "conditions": only_params("S05", {"big": [6]})}, "INFEASIBLE", 0),  # default S11: empty F
    ({"game": "L", "m": 8, "seed": 1, "mode": "strict",
      "conditions": only_params("S02", {"range": [6, 6]})}, "PARTIAL", 4),
    ({"game": "P", "m": 1, "seed": 1, "mode": "strict",
      "conditions": only_params("S03", {"range": [21, 21]})}, "INFEASIBLE", 0),
    ({"game": "P", "m": 6, "seed": 1,
      "conditions": locked(only_params("S05", {"big": [6]}), "S05")}, "PARTIAL", 3),
]


def replay(payload: dict, response: object) -> list[dict[str, dict]]:
    """Stages the log claims, each step checked against SPEC 5.3; the last one is applied."""
    game = payload["game"]
    asked = payload.get("conditions", {})
    stage = {cid: {**defaults(game)[cid], **asked.get(cid, {}).get("params", {})} for cid in FREE}
    fixed = {cid for cid in FREE if asked.get(cid, {}).get("locked")}
    order = [c for c in payload.get("relax_order", ORDER) if c in FREE and c not in fixed]
    want = []
    for cid in order:
        want += [(cid, enabled, params)
                 for enabled, params in spec_relaxed(game, cid, stage[cid])]
    stages = [dict(stage)]
    for entry, (cid, enabled, params) in zip(response.relaxation_log, want):
        if (entry.condition, entry.before["enabled"], entry.after["enabled"]) != (
                cid, True, enabled) or key(cid, entry.before["params"]) != key(cid, stage[cid]) \
                or key(cid, entry.after["params"]) != key(cid, params):
            raise AssertionError(f"log entry differs from SPEC 5.3: {entry}")
        if enabled:
            stage[cid] = params
        else:
            del stage[cid]
        stages.append(dict(stage))
    if len(stages) != len(response.relaxation_log) + 1:
        raise AssertionError("the log is longer than SPEC 5.3 allows")
    return stages


def summaries(game: str, wanted: list[dict[str, dict]]) -> list[dict]:
    """Reference F of several condition sets in one pass: size, per-filter counts, extremes."""
    n, tau = POOL[game], TAU[game]
    out = [{"size": 0, "counts": dict.fromkeys(stage, 0), "odd": [6, 0], "big": [6, 0],
            "sum": [largest_sum(n), 0]} for stage in wanted]
    for rows in every_combination(n):
        q = Measures(rows)
        truth: dict[tuple, np.ndarray] = {}
        for found, stage in zip(out, wanted):
            joint = np.ones(len(rows), dtype=bool)
            for cid, params in stage.items():
                name = key(cid, params)
                if name not in truth:
                    truth[name] = holds(cid, params, q)
                found["counts"][cid] += int(np.count_nonzero(truth[name]))
                joint &= truth[name]
            here = int(np.count_nonzero(joint))
            if not here:
                continue
            found["size"] += here
            for name, values in (("odd", q("odd")), ("big", q(("big", tau))), ("sum", q("sum"))):
                kept = values[joint]
                found[name] = [min(found[name][0], int(kept.min())),
                               max(found[name][1], int(kept.max()))]
    return out


def proven(number: int, found: dict, payload: dict) -> bool:
    """Whether SPEC 5.2 proof `number` really holds for the reference F of one stage."""
    n, m, tau = POOL[payload["game"]], payload["m"], TAU[payload["game"]]
    if not found["size"]:
        return number in (1, 3, 4)   # nothing passes, so no set of tickets exists
    if number == 1 or not payload.get("h4_disjoint", True):
        return False
    if number == 3:
        return any(m * low > members for low, members in (
            (found["odd"][0], (n + 1) // 2), (6 - found["odd"][1], n // 2),
            (found["big"][0], n - tau), (6 - found["big"][1], tau)))
    used = 6 * m
    return number == 4 and used <= n and (
        sum(range(1, used + 1)) > m * found["sum"][1]
        or sum(range(n - used + 1, n + 1)) < m * found["sum"][0])


class RequestTest(unittest.TestCase):
    """Real generate() answers to legal requests, checked without any engine predicate."""

    def test_tickets_relaxation_log_and_counts(self) -> None:
        runs = []
        for payload, status, count in REQUESTS:
            with self.subTest(payload=payload):
                response = generate(payload)
                self.assertEqual((response.status.value, len(response.tickets)), (status, count),
                                 response.diagnostics.messages)
                runs.append((payload, response, replay(payload, response)))
                self.check_tickets(payload, response, runs[-1][2][-1])
        claimed = {int(entry.reason.split("by proof ")[1].split()[0])
                   for _, response, _ in runs for entry in response.relaxation_log}
        self.assertEqual(claimed, {1, 3, 4})  # each kind of justification is really reached
        for game in ("L", "P"):
            wanted: dict[tuple, dict] = {}
            for payload, _, stages in runs:
                if payload["game"] == game:
                    for stage in stages:
                        wanted[tuple(key(c, p) for c, p in stage.items())] = stage
            found = dict(zip(wanted, summaries(game, list(wanted.values()))))
            for payload, response, stages in runs:
                if payload["game"] != game:
                    continue
                facts = [found[tuple(key(c, p) for c, p in stage.items())] for stage in stages]
                with self.subTest(payload=payload):
                    diag = response.diagnostics
                    # relaxed only past a stage that the reference itself shows to be impossible
                    for entry, stage_facts in zip(response.relaxation_log, facts):
                        number = int(entry.reason.split("by proof ")[1].split()[0])
                        self.assertTrue(proven(number, stage_facts, payload), entry)
                    if diag.feasible_count is not None:
                        self.assertEqual((diag.feasible_count, diag.pass_count_by_condition),
                                         (facts[-1]["size"], facts[-1]["counts"]))
                    applied = {c: v.to_dict() for c, v in response.applied_conditions.items()}
                    total = count_passes({"game": game, "m": 1, "conditions": applied})
                    self.assertEqual((total.joint_count, total.pass_count_by_condition),
                                     (facts[-1]["size"], facts[-1]["counts"]))

    def check_tickets(self, payload: dict, response: object, applied: dict) -> None:
        game, n = payload["game"], POOL[payload["game"]]
        mains = [t.main for t in response.tickets]
        seconds = [t.second for t in response.tickets]
        for main in mains:
            self.assertEqual(sorted(set(main)), list(main))
            self.assertEqual(len(main), 6)
            self.assertTrue(1 <= main[0] and main[-1] <= n)
        self.assertEqual(len(set(mains)), len(mains))
        if payload.get("h4_disjoint", True):
            used = [x for main in mains for x in main]
            self.assertEqual(len(used), len(set(used)))
        if game == "P":
            self.assertTrue(all(1 <= b <= 8 for b in seconds))
            if payload.get("h6_second_disjoint", True):
                self.assertEqual(len(set(seconds)), len(seconds))
        else:
            self.assertEqual(seconds, [None] * len(mains))
        if mains:
            q = Measures(np.array(mains, dtype=np.int8))
            for cid, params in applied.items():
                self.assertTrue(holds(cid, params, q).all(), (cid, params))
        final = response.applied_conditions
        self.assertEqual({c for c in FREE if final[c].enabled}, set(applied))
        for cid, params in applied.items():
            self.assertEqual(key(cid, final[cid].to_dict()["params"]), key(cid, params))
        self.assertEqual({s.condition for s in response.suspended}, set(DATA_CONDITIONS))
        for cid, asked in payload.get("conditions", {}).items():
            if asked.get("locked"):
                self.assertTrue(final[cid].enabled and final[cid].locked)
        if payload.get("mode") == "strict":
            self.assertEqual(response.relaxation_log, [])
        if mains:
            self.assertEqual(verify_tickets(
                parse_request(payload), response.tickets, final, suspended=response.suspended,
                partial=response.status.value == "PARTIAL"), [])


if __name__ == "__main__":
    unittest.main()

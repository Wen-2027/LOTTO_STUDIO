"""Mixed requests in parallel threads; every returned ticket is re-checked here.

The checker is written from SPEC 1-2 in plain Python and uses neither the engine's
filters nor its verifier. All inputs are abstract, never draw records.
"""
from __future__ import annotations

import threading
import time
import unittest
from collections import Counter
from itertools import combinations
from unittest import mock

from test_engine_support import abstract_random_history

from lotto_studio.engine import api, count_passes, generate

POOL = {"L": 49, "P": 38}
SECOND = {"L": 0, "P": 8}
# wall time a request may use beyond its own budget (builds, verification, a busy CI box)
MARGIN_S = 10.0


def _plain(value: object) -> object:
    return list(value) if isinstance(value, tuple) else value


def _last_seen(draws: list[set[int]]) -> dict[int, int]:
    return {x: i for i, draw in enumerate(draws) for x in draw}


def _passes(cid: str, p: dict, payload: dict):
    """Predicate over one ascending ticket for condition `cid` with parameters `p`."""
    n = POOL[payload["game"]]
    draws = [set(d["main"]) for d in payload.get("history", [])]
    previous = payload.get("previous_draw")
    previous = set(previous["main"]) if previous else (draws[-1] if draws else None)

    def within(value: int, bounds) -> bool:
        return bounds[0] <= value <= bounds[1]

    if cid == "S02":
        return lambda a: within(sum(x % 2 for x in a), p["range"])
    if cid == "S03":
        return lambda a: within(sum(a), p["range"])
    if cid == "S04":
        def longest_run(a):
            best = run = 1
            for low, high in zip(a, a[1:]):
                run = run + 1 if high == low + 1 else 1
                best = max(best, run)
            return best <= p["c"]
        return longest_run
    if cid == "S05":
        return lambda a: sum(x > p["tau"] for x in a) in p["big"]
    if cid == "S06":
        window = draws if p["W"] == 0 else draws[-p["W"]:]
        count = Counter(x for draw in window for x in draw)
        seen = _last_seen(draws)
        order = sorted(range(1, n + 1), key=lambda x: (-count[x], -seen.get(x, -1), x))
        hot, cold = set(order[:p["hot_n"]]), set(order[-p["cold_n"]:])
        return lambda a: within(len(hot & set(a)), p["hot_range"]) and within(len(cold & set(a)), p["cold_range"])
    if cid == "S07":
        seen = _last_seen(draws)
        gap = {x: len(draws) - 1 - seen[x] if x in seen else len(draws) for x in range(1, n + 1)}
        return lambda a: within(sum(gap[x] >= p["theta"] for x in a), p["range"])
    if cid == "S08":
        return lambda a: within(len({high - low for low, high in combinations(a, 2)}) - 5, p["range"])
    if cid == "S09":
        return lambda a: max(Counter(x % 10 for x in a).values()) <= p["M"]
    if cid == "S10":
        def segments(a):
            used = Counter(min((x - 1) // 10, 4) for x in a)
            return max(used.values()) <= p["u"] and len(used) >= p["v"]
        return segments
    if cid == "S11":
        return lambda a: within(a[-1] - a[0], p["range"])
    if cid == "S12":
        return lambda a: all(p["p"] <= high - low <= p["q"] for low, high in zip(a, a[1:]))
    if cid == "S13":
        pairs = Counter(pair for draw in draws[-p["W"]:] for pair in combinations(sorted(draw), 2))
        return lambda a: all(pairs[pair] <= p["cmax"] for pair in combinations(a, 2))
    if cid == "S14":
        return lambda a: within(len(previous & set(a)), p["range"])
    raise KeyError(cid)


def violations(payload: dict, response, elapsed: float) -> list[str]:
    """Everything wrong with `response` as an answer to `payload`."""
    bad: list[str] = []
    status, tickets, diag = response.status.value, response.tickets, response.diagnostics
    n, m = POOL[payload["game"]], payload["m"]
    mains = [t.main for t in tickets]

    expected = {"FEASIBLE": len(tickets) == m, "PARTIAL": 1 <= len(tickets) < m}
    if not expected.get(status, not tickets):
        bad.append(f"{status} with {len(tickets)} of {m} tickets")
    for a in mains:
        if len(a) != 6 or list(a) != sorted(set(a)) or not all(1 <= x <= n for x in a):
            bad.append(f"H1-H3 {a}")
    if len(set(mains)) != len(mains):
        bad.append("identical tickets")
    if payload.get("h4_disjoint", True) and len({x for a in mains for x in a}) != 6 * len(mains):
        bad.append("H4 overlap")
    seconds = [t.second for t in tickets]
    if not SECOND[payload["game"]]:
        if any(b is not None for b in seconds):
            bad.append("second zone in L")
    elif not all(b is not None and 1 <= b <= 8 for b in seconds):
        bad.append(f"H5 {seconds}")
    elif payload.get("h6_second_disjoint", True) and len(set(seconds)) != len(seconds):
        bad.append(f"H6 {seconds}")

    applied = response.applied_conditions
    relaxed = {entry.condition for entry in response.relaxation_log}
    for cid, asked in payload.get("conditions", {}).items():
        if not asked.get("locked") or status == "DATA_UNAVAILABLE":
            continue
        kept = applied.get(cid)
        if kept is None or not (kept.enabled and kept.locked) or cid in relaxed \
                or any(_plain(kept.params[k]) != _plain(v) for k, v in asked["params"].items()):
            bad.append(f"locked {cid} was changed")
        elif cid != "S01" and not all(map(_passes(cid, asked["params"] | {
                k: v for k, v in kept.params.items() if k not in asked["params"]}, payload), mains)):
            bad.append(f"locked {cid} violated")
    if tickets:
        for cid, condition in applied.items():
            if condition.enabled and cid != "S01" \
                    and not all(map(_passes(cid, dict(condition.params), payload), mains)):
                bad.append(f"applied {cid} violated")

    reasons = {"PARTIAL": response.shortfall_reason, "UNKNOWN": diag.limit_hit or diag.messages,
               "INFEASIBLE": diag.proof, "DATA_UNAVAILABLE": diag.messages,
               "INVALID_REQUEST": diag.messages, "FEASIBLE": True}
    if not reasons[status]:
        bad.append(f"{status} without a reason")
    if diag.nodes > payload.get("node_limit", 2_000_000):
        bad.append(f"nodes {diag.nodes}")
    if elapsed > payload.get("time_limit_ms", 30_000) / 1000 + MARGIN_S:
        bad.append(f"took {elapsed:.1f}s")
    bad += [m for m in diag.messages if m.startswith(("verification failed", "out of memory"))]
    return bad


class Parallel:
    """Run requests in threads and keep what each one returned or raised."""

    def __init__(self) -> None:
        self.done: dict[str, tuple[dict, object, float]] = {}
        self.errors: list[tuple[str, BaseException]] = []
        self.threads: dict[str, threading.Thread] = {}

    def start(self, name: str, payload: dict, call=generate) -> None:
        def run() -> None:
            began = time.monotonic()
            try:
                self.done[name] = payload, call(payload), time.monotonic() - began
            except BaseException as exc:  # reported by the caller
                self.errors.append((name, exc))

        self.threads[name] = threading.Thread(target=run, name=name, daemon=True)
        self.threads[name].start()

    def join(self, timeout: float) -> list[str]:
        """Names of the threads still running after `timeout` seconds in all."""
        end = time.monotonic() + timeout
        for thread in self.threads.values():
            thread.join(max(0.0, end - time.monotonic()))
        return [name for name, thread in self.threads.items() if thread.is_alive()]


def _locked(**params: dict) -> dict:
    return {cid: {"locked": True, "params": p} for cid, p in params.items()}


def mixed_requests() -> tuple[dict, dict[str, dict]]:
    """(a long request, the others): default, hard, locked and disjoint cases."""
    past_l, past_p = abstract_random_history(600, 49), abstract_random_history(600, 38, seed=2)
    slow = {"game": "L", "m": 8, "mode": "strict", "seed": 1, "time_limit_ms": 8_000,
            "conditions": _locked(S11={"range": [44, 48]}, S02={"range": [2, 4]})}
    others = {
        "default L": {"game": "L", "m": 5, "seed": 2},
        "history L": {"game": "L", "m": 8, "seed": 3, "history": past_l},
        "history P": {"game": "P", "m": 6, "seed": 4, "history": past_p},
        "locked data": {"game": "L", "m": 8, "seed": 5, "history": past_l, "conditions": _locked(
            S06={"W": 50, "hot_n": 9, "cold_n": 14, "hot_range": [0, 2], "cold_range": [0, 2]},
            S07={"theta": 10, "range": [0, 2]}, S13={"W": 500, "cmax": 12}, S14={"range": [0, 1]})},
        "locked odd": {"game": "L", "m": 8, "seed": 6,
                       "conditions": _locked(S02={"range": [6, 6]})},
        "overlap allowed": {"game": "L", "m": 20, "seed": 7, "h4_disjoint": False, "conditions":
                            _locked(S02={"range": [3, 3]}, S03={"range": [140, 160]})},
        "over capacity": {"game": "P", "m": 8, "seed": 8},
        "second disjoint": {"game": "P", "m": 8, "seed": 9, "h4_disjoint": False,
                            "history": past_p, "conditions": _locked(S09={"M": 1})},
        "infeasible": {"game": "P", "m": 6, "mode": "strict", "seed": 10,
                       "conditions": _locked(S05={"tau": 19, "big": [6]})},
        "node bound": {"game": "L", "m": 8, "mode": "strict", "seed": 11, "node_limit": 3_000,
                       "conditions": _locked(S03={"range": [95, 95]})},
        "no time": {"game": "L", "m": 5, "seed": 12, "time_limit_ms": 1},
        "no data": {"game": "L", "m": 5, "seed": 13, "conditions":
                    _locked(S06={"W": 50, "hot_n": 9, "cold_n": 14})},
    }
    return slow, others


class ConcurrencyTest(unittest.TestCase):
    def test_parallel_requests_break_no_constraint(self) -> None:
        slow, others = mixed_requests()
        run = Parallel()
        with mock.patch.object(api, "STEP_ASIDE_AFTER_S", 0.2):  # exercise the lock hand-off
            run.start("slow", slow)
            waited = time.monotonic() + 30
            while not api._ASIDE_SLOT.locked() and run.threads["slow"].is_alive() \
                    and time.monotonic() < waited:
                time.sleep(0.01)
            handed_over = api._ASIDE_SLOT.locked()
            for name, payload in others.items():
                run.start(name, payload)
            run.start("count", {"game": "P", "m": 1}, count_passes)
            stuck = run.join(120)

        self.assertEqual((stuck, run.errors), ([], []))
        self.assertTrue(handed_over, "the long search never left the lock")
        counted = run.done.pop("count")[1]
        self.assertTrue(counted.messages if counted.error else counted.joint_count > 0)
        self.assertEqual(sorted(run.done), sorted([*others, "slow"]))
        for name, (payload, response, elapsed) in run.done.items():
            with self.subTest(name=name, status=response.status.value):
                self.assertEqual(violations(payload, response, elapsed), [])
        # not vacuous: tickets really were produced and checked
        self.assertGreater(sum(len(r.tickets) for _, r, _ in run.done.values()), 20)
        for lock in (api._MEMORY_LOCK, api._ASIDE_SLOT, api._COUNT_LOCK):
            self.assertFalse(lock.locked())


class CheckerTest(unittest.TestCase):
    """The checker above must reject what it is meant to catch."""

    def test_a_broken_answer_is_reported(self) -> None:
        payload = {"game": "P", "m": 2, "seed": 1, "conditions": _locked(S03={"range": [85, 150]}),
                   "history": abstract_random_history(600, 38)}
        response = generate(payload)
        self.assertEqual(violations(payload, response, 1.0), [])
        response.tickets = [type(response.tickets[0])((1, 2, 3, 4, 5, 6), 3)] * 2
        found = " | ".join(violations(payload, response, 99.0))
        for expected in ("identical", "H4", "H6", "locked S03 violated", "applied S04 violated",
                         "took"):
            self.assertIn(expected, found)


if __name__ == "__main__":
    unittest.main()

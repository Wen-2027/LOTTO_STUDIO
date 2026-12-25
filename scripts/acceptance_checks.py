"""Extra checks of the one-shot acceptance (D-048): SPEC 6.1 / 4.1 (T-47), 1.4 (T-48),
6.3 (T-53). Every value returned here is an aggregate: no drawn number, no per-number
count or gap, and no list of hot or cold numbers ever leaves these functions.
"""
from __future__ import annotations

import math
import statistics
import time
from collections import Counter
from itertools import combinations
from math import comb
from typing import Any, Sequence

import numpy as np

from lotto_studio.backtest import (Backtest, EngineStrategy, random_strategy, simulate,
                                   walk_forward)
from lotto_studio.domain.games import GAMES, PICK
from lotto_studio.domain.models import Draw, Ticket
from lotto_studio.engine.api import EARLIER_STAGE_UNCHECKED
from lotto_studio.stats import MainStats, extra_statistics

ZONE_STARTS = (1, 11, 21, 31, 41)          # SPEC 6.1, restated on purpose (cross-check)
EXTRA_WINDOWS = {"full_history": 0, "last_50": 50}
RECENT_PERIODS = 20                         # past periods tried at the ticket ceiling
CONTROL_RUNS = 10_000                       # enough to resolve a 99.9% interval
SECOND_POOL = 8


def cross_check_main(history: Sequence[Draw], game: str, got: MainStats) -> dict[str, bool]:
    """Recompute SPEC 6.1 the slow, obvious way and compare. True = identical."""
    n = GAMES[game].n
    rows = [sorted(d.main) for d in history]
    numbers = range(1, n + 1)
    frequency = {x: sum(x in r for r in rows) for x in numbers}
    gaps = {x: next((i for i, r in enumerate(reversed(rows)) if x in r), None) for x in numbers}
    starts = [z for z in ZONE_STARTS if z <= n]
    zones = [Counter(sum(v >= z for z in starts) - 1 for v in r) for r in rows]
    pairs = Counter(p for r in rows for p in combinations(r, 2))

    def longest(row: list[int]) -> int:
        best = run = 1
        for a, b in zip(row, row[1:]):
            run = run + 1 if b == a + 1 else 1
            best = max(best, run)
        return best

    def histogram(values: list[int], low: int, high: int) -> list[int]:
        return [values.count(v) for v in range(low, high + 1)]

    q = sum((c - len(rows) * PICK / n) ** 2 for c in frequency.values()) / (len(rows) * PICK / n)
    return {
        "frequency_match": got.frequency == frequency,
        "gaps_match": got.gaps == gaps,
        "odd_even_match": got.odd_counts == histogram([sum(v % 2 for v in r) for r in rows], 0, PICK),
        "sums_match": got.sums == dict(Counter(sum(r) for r in rows)),
        "consecutive_match": got.longest_runs == histogram([longest(r) for r in rows], 1, PICK),
        "zones_match": (got.zone_numbers == [sum(z[i] for z in zones) for i in range(len(starts))]
                  and got.zones_used == histogram([len(z) for z in zones], 1, len(ZONE_STARTS))
                  and got.zone_peaks == histogram([max(z.values()) for z in zones], 1, PICK)),
        "cooccurrence_match": got.cooccurrence == [
            [0 if i == j else pairs[min(i, j), max(i, j)] for j in numbers] for i in numbers],
        "uniformity_statistic_match": got.uniformity is not None and math.isclose(
            got.uniformity.q_star, q * (n - 1) / (n - PICK), rel_tol=1e-9),
    }


def special_statistics(history: Sequence[Draw], game: str) -> dict[str, Any]:
    """SPEC 4.1 rates of the special / second number, each cross-checked."""
    out: dict[str, Any] = {}
    reach = 2 if game == "L" else 1        # SPEC 4.1 default r
    for label, window in EXTRA_WINDOWS.items():
        got = extra_statistics(history, game, {"W": window})
        if got.error:
            out[label] = {"error": got.error.value}
            continue
        values = [d.extra for d in (history[-window:] if window else history)]
        known = Counter(v for v in values if v is not None)
        pairs = [(a, b) for a, b in zip(values, values[1:]) if a is not None and b is not None]
        out[label] = {
            "sample_periods": got.sample_periods, "missing_periods": got.missing_periods,
            "neighbour_rate": got.neighbour_rate, "repeat_rate": got.repeat_rate,
            "cross_check": {
                "frequency_match": {k: v for k, v in got.frequency.items() if v} == dict(known),
                "neighbour_match": got.neighbour_hits == sum(1 <= abs(a - b) <= reach
                                                       for a, b in pairs),
                "repeat_match": got.repeat_hits == sum(a == b for a, b in pairs),
            },
        }
    return out


class RecordingStrategy(EngineStrategy):
    """EngineStrategy that also keeps one summary row per run."""

    def __init__(self, settings: dict[str, Any]) -> None:
        super().__init__(settings)
        self.runs: list[dict[str, Any]] = []

    def __call__(self, past: tuple[Draw, ...], period: str) -> list[Ticket]:
        start = time.monotonic()
        tickets = super().__call__(past, period)
        response = self.last
        assert response is not None
        self.runs.append({
            "status": response.status.value, "tickets": len(tickets),
            "steps": len(response.relaxation_log),
            "relaxed": sorted({e.condition for e in response.relaxation_log}),
            "feasible": response.diagnostics.feasible_count,
            "suspended": [s.condition for s in response.suspended],
            "limit": response.diagnostics.limit_hit,
            "unconfirmed": EARLIER_STAGE_UNCHECKED in response.diagnostics.messages,
            "seconds": round(time.monotonic() - start, 3),
        })
        return tickets


def _spread(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    return {"min": min(values), "median": statistics.median(values), "max": max(values)}


def summarise(runs: list[dict[str, Any]], m: int) -> dict[str, Any]:
    return {
        "runs": len(runs),
        "statuses": dict(Counter(r["status"] for r in runs)),
        "short_of_requested": sum(r["tickets"] < m for r in runs),
        "relaxed_runs": sum(r["steps"] > 0 for r in runs),
        "relaxation_steps": _spread([r["steps"] for r in runs]),
        "relaxed_conditions": dict(Counter(c for r in runs for c in r["relaxed"])),
        "feasible_count": _spread([r["feasible"] for r in runs if r["feasible"] is not None]),
        "suspended_conditions": dict(Counter(c for r in runs for c in r["suspended"])),
        "limit_hit": dict(Counter(r["limit"] for r in runs if r["limit"])),
        "least_steps_unconfirmed": sum(r["unconfirmed"] for r in runs),
        "seconds": _spread([r["seconds"] for r in runs]),
    }


def ticket_ceiling(game: str) -> int:
    """SPEC 2 capacity with H4 and H6 on: the largest m a default request can ask."""
    spec = GAMES[game]
    cap = spec.n // PICK
    return min(cap, SECOND_POOL) if spec.second_n else cap


def feasibility(history: tuple[Draw, ...], game: str, default_m: int, seed: int,
                walked: list[dict[str, Any]]) -> dict[str, Any]:
    """SPEC 1.4 on real history: all 14 conditions, default settings, m and the ceiling.

    `latest` asks for the next, not yet drawn, period. `past_periods` uses only the draws
    before each period; for `default_m` the back-test's own runs are reused.
    """
    out: dict[str, Any] = {"note": "relaxation_steps is what the engine returned; where "
                                   "least_steps_unconfirmed it is not proven to be the fewest"}
    for m in (default_m, ticket_ceiling(game)):
        strategy = RecordingStrategy({"game": game, "m": m, "seed": seed})
        strategy(history, "next")
        latest = dict(strategy.runs.pop())
        response = strategy.last
        assert response is not None
        total = comb(GAMES[game].n, PICK)
        latest["pass_ratio"] = {
            cid: round(count / total, 4)
            for cid, count in response.diagnostics.pass_count_by_condition.items()}
        past = walked if m == default_m else []
        if not past:
            for t in range(len(history) - RECENT_PERIODS, len(history)):
                strategy(history[:t], history[t].period)
            past = strategy.runs
        out[f"m={m}"] = {"latest": latest, "past_periods": summarise(past, m)}
    return out


def leakage_and_repeat(history: tuple[Draw, ...], game: str, result: Backtest,
                       settings: dict[str, Any]) -> dict[str, Any]:
    """SPEC 6.3: a period's tickets come out again from the earlier draws alone.

    The strategy is called directly with H(<t), not through walk_forward, so a walk
    that showed it the judged draw (or any later one) produces a difference.
    """
    usable = [i for i, p in enumerate(result.periods) if not p.time_limited]
    picks = sorted({usable[0], usable[len(usable) // 2], usable[-1]}) if usable else []
    identical = different = not_comparable = 0
    for i in picks:
        t = result.warmup + i
        strategy = EngineStrategy(settings)
        again = tuple(strategy(history[:t], history[t].period))
        if again == result.periods[i].tickets:
            identical += 1
        elif strategy.time_limited or strategy.refine_limited or result.periods[i].refine_limited:
            not_comparable += 1            # wall-clock bounded runs are not reproducible
        else:
            different += 1
    return {"sampled": len(picks), "identical": identical, "different": different,
            "not_comparable": not_comparable, "passed": different == 0 and identical > 0}


def random_control(history: tuple[Draw, ...], game: str, m: int, seed: int,
                   warmup: int) -> dict[str, Any]:
    """SPEC 6.3: a fixed-seed random strategy lands inside the 99.9% interval."""
    result = walk_forward(game, history, random_strategy(game, m, seed), warmup=warmup)
    totals = simulate(result, runs=CONTROL_RUNS, seed=seed).total_hits
    low, high = (float(x) for x in np.quantile(totals, [0.0005, 0.9995]))
    return {"total_first_zone_hits": result.total_hits, "interval_99_9": [low, high],
            "simulation_runs": CONTROL_RUNS, "within": low <= result.total_hits <= high}

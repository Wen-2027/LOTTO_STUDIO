"""Random baseline and tests for a back-test (SPEC 6.2).

One random ticket, x first-zone hits and y special / second hit:
    大樂透  P(x,y) = C(6,x) C(1,y) C(42, 6-x-y) / C(49,6)
    威力彩  P(x,y) = C(6,x) C(32, 6-x) / C(38,6) * (1/8 if y else 7/8)
Union hits of disjoint tickets covering K numbers in one period are hypergeometric:
    E = 6 K / n,   Var = 6 (K/n) (1 - K/n) (n-6) / (n-1)        (SPEC: K = 6m)

Simulation: by symmetry, random legal tickets against the observed draws are
distributed like fixed tickets against random draws, whatever the draws were. So
with H4 the m tickets are the blocks of six positions of a random order and the drawn
numbers are seven random positions (six main, one special); without H4 the tickets are
independent (two identical ones, probability below 0.03% per period, are not redrawn).

Tests: a tier with one ticket per period is compared by the exact two-sided binomial
test X ~ Bin(T, p); anything with several tickets per period, whose outcomes depend on
each other, against the simulation (at least 1,000 runs). With M tests in all (tiers
and totals, times the number of settings compared) each uses the level alpha / M.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import asdict, dataclass
from math import comb
from typing import Any

import numpy as np

from ..domain.games import GAMES, PICK
from ..domain.prizes import PrizeTable
from .walk import Backtest

MIN_RUNS = 1_000
MAX_RUNS = 100_000  # ceiling; beyond its resolution nothing is claimed
_CHUNK_ROWS = 100_000   # simulated periods held at once


def simulation_runs(tests: int, alpha: float = 0.05) -> int:
    """Runs giving a simulated p-value room under the level alpha / tests.

    The smallest two-sided p-value of R runs is 2 / (R + 1). With R = 10 * tests / alpha
    it is a fifth of the level, so up to four simulated values may be as extreme as the
    observed one and the check can still be flagged.
    """
    return min(MAX_RUNS, max(MIN_RUNS, math.ceil(10 * tests / alpha)))


def cell_pmf(game: str) -> np.ndarray:
    """P(x, y) of one random ticket, indexed [x][y]."""
    n = GAMES[game].n
    out = np.zeros((PICK + 1, 2))
    for x in range(PICK + 1):
        if game == "L":
            for y in (0, 1):
                if x + y <= PICK:
                    out[x, y] = comb(PICK, x) * comb(n - PICK - 1, PICK - x - y) / comb(n, PICK)
        else:
            first = comb(PICK, x) * comb(n - PICK, PICK - x) / comb(n, PICK)
            out[x] = first * 7 / 8, first / 8
    return out


def tier_probabilities(game: str, table: PrizeTable) -> dict[str, float]:
    pmf, ranks = cell_pmf(game), table.ranks()
    return {tier.name: float(pmf[ranks == rank].sum()) for rank, tier in enumerate(table.tiers, 1)}


def union_hit_moments(game: str, covered: list[int]) -> tuple[float, float]:
    """Mean and variance of total union hits, one hypergeometric per period (K = covered)."""
    n = GAMES[game].n
    mean = sum(PICK * k / n for k in covered)
    variance = sum(PICK * (k / n) * (1 - k / n) * (n - PICK) / (n - 1) for k in covered)
    return mean, variance


def binomial_two_sided(k: int, trials: int, p: float) -> float:
    """Exact two-sided p-value: total probability of outcomes no likelier than k."""
    if not 0 <= k <= trials or not 0 < p < 1:
        raise ValueError("need 0 <= k <= trials and 0 < p < 1")
    logs = np.array([math.lgamma(trials + 1) - math.lgamma(i + 1) - math.lgamma(trials - i + 1)
                     + i * math.log(p) + (trials - i) * math.log1p(-p) for i in range(trials + 1)])
    pmf = np.exp(logs)
    return min(1.0, float(pmf[pmf <= pmf[k] * (1 + 1e-7)].sum()))


def simulated_p(observed: float, samples: np.ndarray) -> float:
    """Two-sided p-value of `observed` among the simulated values (add-one estimate)."""
    above = (1 + np.count_nonzero(samples >= observed)) / (samples.size + 1)
    below = (1 + np.count_nonzero(samples <= observed)) / (samples.size + 1)
    return float(min(1.0, 2 * min(above, below)))


@dataclass
class Simulation:
    runs: int
    seed: int
    total_hits: np.ndarray                       # per run
    extra_hits: np.ndarray                       # per run, periods with a value
    tiers: dict[tuple[str, str], np.ndarray]     # like Backtest.tier_counts, per run


def _first_zone(rng: np.random.Generator, game: str, rows: int, m: int,
                disjoint: bool) -> tuple[np.ndarray, np.ndarray]:
    """(x, special hit) of m random tickets in each of `rows` periods."""
    n = GAMES[game].n
    if not disjoint:
        cells = rng.choice(2 * (PICK + 1), size=(rows, m), p=cell_pmf(game).ravel())
        return cells // 2, (cells % 2).astype(bool)
    numbers = np.tile(np.arange(n, dtype=np.int8), (rows, 1))
    drawn = rng.permuted(numbers, axis=1)[:, :PICK + 1]   # six main positions, one special
    block = np.where(drawn < PICK * m, drawn // PICK, -1)
    x = np.stack([(block[:, :PICK] == i).sum(axis=1) for i in range(m)], axis=1)
    return x, block[:, PICK:] == np.arange(m)


def _second_zone(rng: np.random.Generator, rows: int, m: int, distinct: bool) -> np.ndarray:
    if distinct:
        return rng.integers(8, size=(rows, 1)) == np.arange(m)
    return rng.integers(8, size=(rows, m)) == 0


def simulate(result: Backtest, *, runs: int = MIN_RUNS, seed: int = 0, h4_disjoint: bool = True,
             h6_second_disjoint: bool = True) -> Simulation:
    """Random legal tickets in the same numbers per period as the back-test's."""
    if runs < MIN_RUNS:
        raise ValueError(f"SPEC 6.2 asks for at least {MIN_RUNS} runs")
    game = result.game
    groups: dict[tuple[int, PrizeTable | None, bool], int] = defaultdict(int)
    for p in result.periods:
        if h4_disjoint and len({x for t in p.tickets for x in t.main}) != PICK * len(p.tickets):
            raise ValueError("tickets overlap: simulate with h4_disjoint=False")
        if (h6_second_disjoint and GAMES[game].second_n
                and len({t.second for t in p.tickets}) != len(p.tickets)):
            raise ValueError("second numbers repeat: simulate with h6_second_disjoint=False")
        if p.tickets:
            groups[len(p.tickets), p.table, p.extra_hits is not None] += 1

    rng = np.random.default_rng(seed)
    total = np.zeros(runs, dtype=np.int64)
    extra = np.zeros(runs, dtype=np.int64)
    tiers: dict[tuple[str, str], np.ndarray] = {
        key: np.zeros(runs, dtype=np.int64) for key in result.tier_counts()}
    for (m, table, has_extra), periods in groups.items():
        step = max(1, _CHUNK_ROWS // periods)
        for start in range(0, runs, step):
            chunk = slice(start, min(runs, start + step))
            size = chunk.stop - chunk.start
            x, y = _first_zone(rng, game, size * periods, m, h4_disjoint)
            if GAMES[game].second_n:
                y = _second_zone(rng, size * periods, m, h6_second_disjoint)
            x, y = x.reshape(size, -1), y.reshape(size, -1)
            total[chunk] += x.sum(axis=1)
            if not has_extra:
                continue
            extra[chunk] += y.sum(axis=1)
            if table is None:
                continue
            ranks = table.ranks()[x, y.astype(np.int8)]
            for rank, tier in enumerate(table.tiers, 1):
                tiers[table.first_period, tier.name][chunk] += (ranks == rank).sum(axis=1)
    return Simulation(runs, seed, total, extra, tiers)


@dataclass(frozen=True)
class Check:
    name: str
    observed: int
    expected: float
    p_value: float
    method: str                    # "binomial" or "simulation"
    significant: bool              # p_value < alpha / M


def compare(result: Backtest, simulation: Simulation, *, alpha: float = 0.05,
            configurations: int = 1) -> list[Check]:
    """Observed counts against chance; `configurations` = settings being compared."""
    rows: list[tuple[str, int, float, float, str]] = [
        ("first-zone hits", result.total_hits, float(simulation.total_hits.mean()),
         simulated_p(result.total_hits, simulation.total_hits), "simulation")]
    if any(p.extra_hits is not None for p in result.periods):
        rows.append(("special or second hits", result.total_extra_hits,
                     float(simulation.extra_hits.mean()),
                     simulated_p(result.total_extra_hits, simulation.extra_hits), "simulation"))
    observed = result.tier_counts()
    for (first_period, name), count in observed.items():
        graded = [p for p in result.periods
                  if p.ranks is not None and p.table.first_period == first_period]
        samples = simulation.tiers[first_period, name]
        label = f"{name} (table from {first_period})"
        if all(len(p.tickets) <= 1 for p in graded):
            trials = sum(len(p.tickets) for p in graded)
            p_one = tier_probabilities(result.game, graded[0].table)[name]
            rows.append((label, count, trials * p_one,
                         binomial_two_sided(count, trials, p_one), "binomial"))
        else:
            rows.append((label, count, float(samples.mean()), simulated_p(count, samples),
                         "simulation"))
    level = alpha / (len(rows) * configurations)
    return [Check(name, n, expected, p, method, bool(p < level))
            for name, n, expected, p, method in rows]


def report(result: Backtest, simulation: Simulation, checks: list[Check],
           settings: dict[str, Any], *, alpha: float = 0.05,
           configurations: int = 1) -> dict[str, Any]:
    """What SPEC 6.3 asks a report to list: periods, segment, settings, hashes."""
    return {
        "game": result.game,
        "segment": {"first_period": result.segment[0], "last_period": result.segment[1]},
        "history_hash": result.history_hash,
        "judged_periods": len(result.periods),
        "judged_from": result.periods[0].period, "judged_to": result.periods[-1].period,
        "warmup_periods": result.warmup,
        "tickets": sum(len(p.tickets) for p in result.periods),
        "periods_without_tickets": sum(not p.tickets for p in result.periods),
        "settings": settings,
        "hit_counts": result.hit_counts(),
        "unverified_rule_periods": len(result.unverified_periods),
        "missing_extra_periods": len(result.missing_extra_periods),
        "time_limited_periods": len(result.time_limited_periods),
        "time_limited_period_ids": result.time_limited_periods,
        "refine_limited_periods": len(result.refine_limited_periods),
        "refine_limited_period_ids": result.refine_limited_periods,
        "simulation": {"runs": simulation.runs, "seed": simulation.seed},
        "alpha": alpha, "tests_counted": len(checks) * configurations,
        "checks": [asdict(c) for c in checks],
    }

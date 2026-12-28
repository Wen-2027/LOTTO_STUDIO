"""Exact random-ticket baseline and tests for a back-test (SPEC 6.2, D-087, D-089).

The baseline is random legal tickets, as many per period as the back-test bought, against
the draws actually observed. Nothing is sampled and no draw is simulated: every figure is
a count of tickets. For one observed draw, random tickets hit according to a law that does
not depend on which numbers were drawn (relabel the numbers), so the observed draws enter
through the judged periods (ticket count, tier table, special number present) and through
the observed counts.

Derivation. n numbers (49 or 38), 6 drawn; m tickets; x_j = first-zone hits of ticket j,
S = sum x_j; y_j = 1 if ticket j has the special (大樂透) or second (威力彩) number.
First zone, H4 on (disjoint tickets), multivariate hypergeometric:
    P(x) = prod C(6, x_j) * C(n - 6m, 6 - S) / C(n, 6)
H4 off (independent tickets given the draw):
    P(x) = prod C(6, x_j) C(n - 6, 6 - x_j) / C(n, 6)
Random legal tickets may not repeat, which "independent" ignores: with N = C(n, 6) the
mean is the same and the variance of any count differs by at most (m - 1) / (N - 1) of
itself (under 1.8e-5 for m <= 50).
大樂透, the special is one of the n - 6 numbers not drawn, of which ticket j holds 6 - x_j:
    H4 on:  P(y_j = 1 | x) = (6 - x_j) / (n - 6), at most one ticket;
            none with (n - 6 - 6m + S) / (n - 6)
    H4 off: y_j independent, each 1 with (6 - x_j) / (n - 6)
威力彩, independent of the first zone:
    H6 on (distinct second numbers): ticket j alone with 1/8, none with (8 - m) / 8
    H6 off: y_j independent, each 1 with 1/8
One ticket alone has the P(x, y) of SPEC 4.2 in every case.

Each test counts V = sum over periods and tickets of v(x_j, y_j): v = x (first-zone
hits), y (special or second hits) or [rank of (x, y) = r] (one prize tier). Tickets of one
period are dependent, so the law of sum_j v is built jointly, ticket by ticket, with the
state (S, extra number taken, value) in exact integers (period_pmf). Periods are
independent, so the law of V is the convolution of the period laws; equal periods are
raised to a power by repeated squaring. E[V] = tickets * E[v] by linearity.

Numerics. Convolution is direct (an FFT's absolute error would drown the tails) and adds
non-negative terms only. After each step the outer tails holding less than 1e-40 are cut,
which loses under 1e-35 of mass over thousands of periods; the result is renormalised. So
a p-value below about 1e-30 is only known to be that small, far under any level used.

Cost. One period: O(m * 14 * states), states <= 7 * 2 * 7 with H4, 2 * (6m + 1) without.
T periods: W = support kept, about min(6mT, 27 standard deviations of V), so W grows as
sqrt(T) with H4 and sqrt(mT) without; time O(W^2) per group of equal periods, space O(W).

Tests. Two-sided p = min(1, 2 min(P(V >= obs), P(V <= obs))), the doubled smaller tail.
A tier with at most one ticket per period keeps the exact binomial test X ~ Bin(T, p),
two-sided by total probability of outcomes no likelier than the observed one (SPEC 6.2).
With M tests in all (tiers and totals, times the number of settings compared) each uses
the level alpha / M. A central interval of level c runs from the smallest k with
P(V <= k) >= (1 - c) / 2 to the smallest k with P(V <= k) >= (1 + c) / 2.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from functools import lru_cache
from math import comb
from typing import Any, Iterable, Mapping

import numpy as np

from ..domain.games import GAMES, PICK
from ..domain.prizes import PrizeTable
from .walk import Backtest

SECOND_POOL = GAMES["P"].second_n
_TINY = 1e-40  # tail mass cut from each side after every convolution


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


@lru_cache(maxsize=1024)
def _period_pmf(game: str, m: int, values: tuple[tuple[int, int], ...], h4: bool,
                h6: bool) -> tuple[float, ...]:
    """period_pmf with a hashable `values`; the integers are exact until the last division."""
    n, special = GAMES[game].n, not GAMES[game].second_n
    exclusive = h4 if special else h6          # the extra number can be on one ticket only
    others = n - PICK if special else SECOND_POOL  # equally likely values of that number
    steps: Counter[tuple[int, int, int]] = Counter()  # (added to S, y, v) -> ticket count
    for x in range(PICK + 1):
        first = comb(PICK, x) * (1 if h4 else comb(n - PICK, PICK - x))
        holds = PICK - x if special else 1
        for y, ways in ((1, holds), (0, 1 if exclusive else others - holds)):
            if first * ways:
                steps[x if h4 else 0, y, values[x][y]] += first * ways
    states: dict[tuple[int, int, int], int] = {(0, 0, 0): 1}  # (S, extra taken, value)
    for _ in range(m):
        grown: defaultdict[tuple[int, int, int], int] = defaultdict(int)
        for (s, taken, v), count in states.items():
            for (dx, y, dv), ways in steps.items():
                if s + dx <= PICK and not (exclusive and taken and y):
                    grown[s + dx, taken | y if exclusive else 0, v + dv] += count * ways
        states = grown
    out = [0] * (m * max(map(max, values)) + 1)
    for (s, taken, v), count in states.items():
        if h4:
            count *= comb(n - PICK * m, PICK - s)
        if exclusive and not taken and count:
            count *= others - (PICK * m - s if special else m)
        out[v] += count
    total = comb(n, PICK) ** (1 if h4 else m) * others ** (1 if exclusive else m)
    assert sum(out) == total
    return tuple(count / total for count in out)


def period_pmf(game: str, m: int, values: np.ndarray, *, h4_disjoint: bool = True,
               h6_second_disjoint: bool = True) -> np.ndarray:
    """Law of sum_j values[x_j, y_j] over the m random tickets of one period.

    `values` is indexed [x][y] like cell_pmf and holds integers >= 0.
    """
    if m < 0 or (h4_disjoint and PICK * m > GAMES[game].n) or (
            GAMES[game].second_n and h6_second_disjoint and m > SECOND_POOL):
        raise ValueError("m exceeds what these switches allow")
    key = tuple((int(row[0]), int(row[1])) for row in values)
    return np.array(_period_pmf(game, m, key, h4_disjoint, h6_second_disjoint))


def _convolve(a: tuple[int, np.ndarray], b: tuple[int, np.ndarray]) -> tuple[int, np.ndarray]:
    """Sum of two independent (offset, pmf), outer tails under _TINY cut."""
    pmf = np.convolve(a[1], b[1])
    low = int(np.searchsorted(np.cumsum(pmf), _TINY))
    high = pmf.size - int(np.searchsorted(np.cumsum(pmf[::-1]), _TINY))
    return a[0] + b[0] + low, pmf[low:high]


@dataclass(frozen=True)
class Distribution:
    """Law of one counted total: P(V = offset + i) = pmf[i]."""
    offset: int
    pmf: np.ndarray
    expected: float

    @classmethod
    def of(cls, periods: Counter[tuple[float, ...]], expected: float) -> "Distribution":
        """Sum of independent periods, given as {period law: number of such periods}."""
        out = (0, np.ones(1))
        for law, count in periods.items():
            power = (0, np.array(law))
            while count:
                if count & 1:
                    out = _convolve(out, power)
                count >>= 1
                if count:
                    power = _convolve(power, power)
        return cls(out[0], out[1] / out[1].sum(), expected)

    def p_value(self, observed: int) -> float:
        """Two-sided p-value: twice the smaller tail including `observed`, at most 1."""
        at = observed - self.offset
        above, below = self.pmf[max(at, 0):].sum(), self.pmf[:max(at + 1, 0)].sum()
        return float(min(1.0, 2 * min(above, below)))

    def interval(self, level: float) -> tuple[int, int]:
        """Central interval holding at least `level` of the probability."""
        cdf = np.cumsum(self.pmf)
        low, high = (self.offset + min(int(np.searchsorted(cdf, q)), cdf.size - 1)
                     for q in ((1 - level) / 2, (1 + level) / 2))
        return low, high


@dataclass(frozen=True)
class Baseline:
    h4_disjoint: bool
    h6_second_disjoint: bool
    total_hits: Distribution
    extra_hits: Distribution                        # periods with a value
    tiers: dict[tuple[str, str], Distribution]      # keyed like Backtest.tier_counts


# (tickets in the period, its prize table, special / second number known) -> periods.
# Periods are independent, so the law of a total depends on these counts alone; a walk
# can be assessed from them and its observed totals, without keeping any period.
Groups = Counter[tuple[int, "PrizeTable | None", bool]]


def period_groups(result: Backtest, *, h4_disjoint: bool = True,
                  h6_second_disjoint: bool = True) -> Groups:
    """The counts of a walk; refuses tickets that the named switches do not allow."""
    game = result.game
    groups: Groups = Counter()
    for p in result.periods:
        if h4_disjoint and len({x for t in p.tickets for x in t.main}) != PICK * len(p.tickets):
            raise ValueError("tickets overlap: compare with h4_disjoint=False")
        if (h6_second_disjoint and GAMES[game].second_n
                and len({t.second for t in p.tickets}) != len(p.tickets)):
            raise ValueError("second numbers repeat: compare with h6_second_disjoint=False")
        groups[len(p.tickets), p.table, p.extra_hits is not None] += 1
    return groups


def exact_baseline(result: Backtest, *, h4_disjoint: bool = True,
                   h6_second_disjoint: bool = True) -> Baseline:
    """Random legal tickets in the same numbers per period as the back-test's."""
    switches = {"h4_disjoint": h4_disjoint, "h6_second_disjoint": h6_second_disjoint}
    return grouped_baseline(result.game, period_groups(result, **switches),
                            result.tier_counts(), **switches)


def grouped_baseline(game: str, groups: Groups, tier_keys: Iterable[tuple[str, str]], *,
                     h4_disjoint: bool = True, h6_second_disjoint: bool = True) -> Baseline:
    """exact_baseline from the counts; `tier_keys` are those of Backtest.tier_counts."""
    cells = cell_pmf(game)

    def total(values: np.ndarray, chosen: list[tuple[int, int]]) -> Distribution:
        """`chosen`: (tickets in the period, number of such periods)."""
        laws: Counter[tuple[float, ...]] = Counter()
        for m, count in chosen:
            laws[tuple(period_pmf(game, m, values, h4_disjoint=h4_disjoint,
                                  h6_second_disjoint=h6_second_disjoint).tolist())] += count
        tickets = sum(m * count for m, count in chosen)
        return Distribution.of(laws, float(tickets * (cells * values).sum()))

    hits = np.repeat(np.arange(PICK + 1)[:, None], 2, axis=1)
    extra = np.repeat(np.arange(2)[None, :], PICK + 1, axis=0)
    tiers = {}
    for first_period, name in tier_keys:
        graded = _graded(groups, first_period)
        chosen = [(m, count) for m, _, count in graded if m]
        table = graded[0][1]
        rank = 1 + [t.name for t in table.tiers].index(name)
        tiers[first_period, name] = total((table.ranks() == rank).astype(int), chosen)
    return Baseline(
        h4_disjoint, h6_second_disjoint,
        total(hits, [(m, count) for (m, _, _), count in groups.items() if m]),
        total(extra, [(m, count) for (m, _, has), count in groups.items() if m and has]), tiers)


def _graded(groups: Groups, first_period: str) -> list[tuple[int, PrizeTable, int]]:
    """(tickets, table, periods) of the periods graded by the table from `first_period`."""
    return [(m, table, count) for (m, table, has_extra), count in groups.items()
            if has_extra and table is not None and table.first_period == first_period]


@dataclass(frozen=True)
class Check:
    name: str
    observed: int
    expected: float
    p_value: float
    method: str                    # "binomial" or "exact"
    significant: bool              # p_value < alpha / M


def compare(result: Backtest, baseline: Baseline, *, alpha: float = 0.05,
            configurations: int = 1) -> list[Check]:
    """Observed counts against chance; `configurations` = settings being compared."""
    return grouped_checks(
        result.game, result.total_hits, result.total_extra_hits, result.tier_counts(),
        period_groups(result, h4_disjoint=False, h6_second_disjoint=False), baseline,
        alpha=alpha, configurations=configurations)


def grouped_checks(game: str, total_hits: int, total_extra_hits: int,
                   tier_counts: Mapping[tuple[str, str], int], groups: Groups,
                   baseline: Baseline, *, alpha: float = 0.05,
                   configurations: int = 1) -> list[Check]:
    """compare from the observed totals and the counts of a walk."""
    rows: list[tuple[str, int, float, float, str]] = []

    def exact(label: str, observed: int, law: Distribution) -> None:
        rows.append((label, observed, law.expected, law.p_value(observed), "exact"))

    exact("first-zone hits", total_hits, baseline.total_hits)
    if any(has_extra for _, _, has_extra in groups):
        exact("special or second hits", total_extra_hits, baseline.extra_hits)
    for (first_period, name), count in tier_counts.items():
        graded = _graded(groups, first_period)
        label = f"{name} (table from {first_period})"
        if all(m <= 1 for m, _, _ in graded):
            trials = sum(m * periods for m, _, periods in graded)
            p_one = tier_probabilities(game, graded[0][1])[name]
            rows.append((label, count, trials * p_one,
                         binomial_two_sided(count, trials, p_one), "binomial"))
        else:
            exact(label, count, baseline.tiers[first_period, name])
    level = alpha / (len(rows) * configurations)
    return [Check(name, n, expected, p, method, bool(p < level))
            for name, n, expected, p, method in rows]


def report(result: Backtest, baseline: Baseline, checks: list[Check],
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
        "baseline": {"method": "exact", "h4_disjoint": baseline.h4_disjoint,
                     "h6_second_disjoint": baseline.h6_second_disjoint},
        "alpha": alpha, "tests_counted": len(checks) * configurations,
        "checks": [asdict(c) for c in checks],
    }

"""Descriptive statistics of the first-zone numbers (SPEC 6.1).

Pure functions of the draws handed in; `extra` is never mixed in (see extra.py) and
nothing here influences how tickets are picked. The caller passes ONE verified,
continuous segment (SPEC 8): draws on the two sides of a GAP_UNVERIFIED boundary must
not be concatenated.

With N draws, each taking k = 6 of n numbers, O_i = draws containing number i:
    E[O_i] = N p,  Var(O_i) = N p (1 - p),  p = k / n
    P(i and j drawn together) = k (k-1) / (n (n-1))  =>  Cov(O_i, O_j) = -N p (1-p) / (n-1)
so sum (O_i - N p)^2 is about N p (1-p) n/(n-1) chi2(n-1). The Pearson statistic
    Q = sum (O_i - N p)^2 / (N p)
is therefore about (n-k)/(n-1) chi2(n-1), and the test uses
    Q* = Q (n-1) / (n-k)  ~  chi2(n-1).
Treating the six numbers of a draw as independent (Q itself against chi2) would make
the test far too reluctant to reject.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Sequence

import numpy as np

from ..domain.games import GAMES, PICK
from ..domain.models import Draw, Status

# the chi-square approximation is flagged when fewer hits than this are expected per number
MIN_EXPECTED = 5.0
ZONE_STARTS = (1, 11, 21, 31, 41)  # zones 1-10, 11-20, 21-30, 31-40, 41-n (as S10)


def chi2_sf(x: float, df: int) -> float:
    """P(chi2 with integer `df` >= 1 exceeds x), from the finite series for integer df.

    even df: exp(-x/2) sum_{i=0}^{df/2-1} (x/2)^i / i!
    odd df:  erfc(sqrt(x/2)) + exp(-x/2) sum_{i=1}^{(df-1)/2} (x/2)^(i-1/2) / Gamma(i+1/2)
    """
    if df < 1:
        raise ValueError("df must be a positive integer")
    if x <= 0:
        return 1.0
    half = x / 2
    shift = 0.5 if df % 2 else 0.0
    head = math.erfc(math.sqrt(half)) if df % 2 else 0.0
    log_half = math.log(half)
    terms = (math.exp((i + shift) * log_half - half - math.lgamma(i + shift + 1))
             for i in range(df // 2))
    return min(1.0, head + math.fsum(terms))


@dataclass(frozen=True)
class Uniformity:
    """Frequency uniformity test; see the module docstring."""
    expected: float            # N k / n per number
    q: float                   # Pearson
    q_star: float              # corrected for drawing without replacement
    df: int
    p_value: float             # P(chi2(df) >= q_star)
    low_expected: bool         # expected < MIN_EXPECTED: read the p-value with caution


def uniformity(counts: Sequence[int] | np.ndarray, draws: int, k: int = PICK) -> Uniformity:
    """Test the n per-number counts of `draws` draws of k numbers each."""
    observed = np.asarray(counts, dtype=np.float64)
    n = observed.size
    if draws < 1 or observed.ndim != 1 or not 0 < k < n or observed.sum() != draws * k:
        raise ValueError("counts must be the n per-number totals of `draws` draws of k")
    expected = draws * k / n
    q = float(((observed - expected) ** 2).sum() / expected)
    q_star = q * (n - 1) / (n - k)
    return Uniformity(expected, q, q_star, n - 1, chi2_sf(q_star, n - 1), expected < MIN_EXPECTED)


@dataclass
class MainStats:
    """`error` is None, INVALID_REQUEST or DATA_UNAVAILABLE (no draws)."""
    error: Status | None = None
    messages: list[str] = field(default_factory=list)
    periods: int = 0                   # sample size
    first_period: str | None = None
    last_period: str | None = None     # data cut-off
    first_date: str | None = None
    last_date: str | None = None
    frequency: dict[int, int] = field(default_factory=dict)
    gaps: dict[int, int | None] = field(default_factory=dict)  # 0 = in the latest draw
    never_seen: list[int] = field(default_factory=list)
    odd_counts: list[int] = field(default_factory=list)        # draws with 0..6 odd numbers
    sums: dict[int, int] = field(default_factory=dict)         # sum of the six -> draws
    sum_mean: float | None = None
    longest_runs: list[int] = field(default_factory=list)      # draws by longest run 1..6
    zone_numbers: list[int] = field(default_factory=list)      # numbers drawn per zone
    zones_used: list[int] = field(default_factory=list)        # draws using 1..5 zones
    zone_peaks: list[int] = field(default_factory=list)        # draws by fullest zone 1..6
    cooccurrence: list[list[int]] = field(default_factory=list)  # [i-1][j-1], diagonal 0
    uniformity: Uniformity | None = None

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["error"] = self.error.value if self.error else None
        return out


def _valid(draw: object, n: int) -> bool:
    return (isinstance(draw, Draw) and isinstance(draw.main, tuple) and len(draw.main) == PICK
            and all(type(x) is int and 1 <= x <= n for x in draw.main)
            and len(set(draw.main)) == PICK)


def main_statistics(history: Sequence[Draw], game: str) -> MainStats:
    """Statistics of `history` (one segment, oldest first). Never raises on bad input."""
    if not isinstance(game, str) or game not in GAMES:
        return MainStats(Status.INVALID_REQUEST, ['game must be "L" or "P"'])
    n = GAMES[game].n
    if not isinstance(history, (list, tuple)) or not all(_valid(d, n) for d in history):
        return MainStats(Status.INVALID_REQUEST, [f"history must be parsed draws of 1..{n}"])
    if not history:
        return MainStats(Status.DATA_UNAVAILABLE, ["no draws"])

    total = len(history)
    table = np.sort(np.array([d.main for d in history], dtype=np.int64), axis=1)
    drawn = np.zeros((total, n), dtype=np.int64)          # draw x number incidence
    drawn[np.arange(total)[:, None], table - 1] = 1
    frequency = drawn.sum(axis=0)
    seen = frequency > 0
    gap = np.argmax(drawn[::-1], axis=0)                  # draws since the latest one

    steps = np.diff(table, axis=1) == 1
    run = longest = np.ones(total, dtype=np.int64)
    for column in range(PICK - 1):
        run = np.where(steps[:, column], run + 1, 1)
        longest = np.maximum(longest, run)
    zones = np.add.reduceat(drawn, [z - 1 for z in ZONE_STARTS if z <= n], axis=1)
    pairs = drawn.T @ drawn
    np.fill_diagonal(pairs, 0)
    values, occurrences = np.unique(table.sum(axis=1), return_counts=True)

    def histogram(data: np.ndarray, low: int, high: int) -> list[int]:
        return np.bincount(data, minlength=high + 1)[low:high + 1].tolist()

    out = MainStats(
        periods=total,
        first_period=history[0].period, last_period=history[-1].period,
        first_date=history[0].date, last_date=history[-1].date,
        frequency={x + 1: int(c) for x, c in enumerate(frequency)},
        gaps={x + 1: int(g) if seen[x] else None for x, g in enumerate(gap)},
        never_seen=(np.flatnonzero(~seen) + 1).tolist(),
        odd_counts=histogram((table % 2).sum(axis=1), 0, PICK),
        sums={int(v): int(c) for v, c in zip(values, occurrences)},
        sum_mean=float(table.sum(axis=1).mean()),
        longest_runs=histogram(longest, 1, PICK),
        zone_numbers=zones.sum(axis=0).tolist(),
        zones_used=histogram((zones > 0).sum(axis=1), 1, len(ZONE_STARTS)),
        zone_peaks=histogram(zones.max(axis=1), 1, PICK),
        cooccurrence=pairs.tolist(),
        uniformity=uniformity(frequency, total),
    )
    if out.uniformity.low_expected:
        out.messages.append(
            f"uniformity: only {out.uniformity.expected:.1f} hits expected per number")
    return out

"""S07 and S09 extended figures (T-83; SPEC 10, ARCHITECTURE 6.8). Descriptive only.

Gaps. A number is drawn with p = 6/n in every period of a fair game, so the gap before it
next appears is geometric: P(g = i) = p (1-p)^i, mean (1-p)/p, P(g <= x) = 1 - (1-p)^(x+1).
A completed gap lies between two appearances inside the segment; the running one is still
open, so it is reported apart and not averaged in.

Gap sum and bands of six numbers, as of before a draw. In a fair game the six drawn are a
uniform choice, so given the history E[sum] = 6/n * sum_x g_x; in the long run each gap is
geometric, E[sum] = 6 (1-p)/p = n - 6 and band [a, b) has probability (1-p)^a - (1-p)^b.
The history figures start at the first period by which every number has appeared (decided
by the past alone), so no gap in them is a lower bound.

Tails. s_d numbers end in digit d. Six distinct numbers take j_d of each group in
prod C(s_d, j_d) ways, so the law of (different tails, most of one tail) is exact by
adding group after group. P(digit d appears) = 1 - C(n - s_d, 6) / C(n, 6), and their sum
is the expected number of different tails.

Cost: O(T * n) for the gaps, a few thousand steps for the tail law.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from math import comb
from typing import Collection, Sequence

import numpy as np

from ..domain.games import GAMES, PICK
from ..domain.models import Draw
from .exclusion import appearances

TAILS = 10
GAP_BANDS = (0, 5, 10, 20)  # [0,5) [5,10) [10,20) [20, more)


@dataclass(frozen=True)
class Gap:
    current: int               # periods since last drawn, 0 = the latest one
    never_seen: bool           # then `current` is only the observed count, a lower bound
    completed: int             # completed gaps observed
    mean: float | None         # of the completed ones
    median: float | None
    longest: int | None
    percentile: float          # P(g <= current) in a fair game
    multiple: float            # current / theoretical mean


def mean_gap(game: str) -> float:
    return (GAMES[game].n - PICK) / PICK


def window_mean_gap(game: str, periods: int) -> float | None:
    """What a completed gap averages when only `periods` periods are looked at: a gap of i
    needs both its ends inside, which leaves periods-1-i starting points, each with chance
    p^2 (1-p)^i. Ratio of the two expectations; None while no gap fits. Tends to mean_gap."""
    if periods < 2:
        return None
    lengths = np.arange(periods - 1)
    weight = (periods - 1 - lengths) * (1 - PICK / GAMES[game].n) ** lengths
    return float((lengths * weight).sum() / weight.sum())


def number_mean_gap(game: str, periods: int) -> float | None:
    """What one number's own mean of completed gaps is expected to be over `periods` periods,
    given that it has one (appears k >= 2 times): E[(periods-k)/(k+1) | k >= 2] with k binomial.
    Not window_mean_gap, which pools all gaps. None while no gap fits; tends to mean_gap."""
    if periods < 2:
        return None
    p = PICK / GAMES[game].n
    q = 1 - p
    none, one = q ** periods, periods * p * q ** (periods - 1)
    # over every k the sum is (1 - q^(periods+1))/p - 1; take off the terms of k = 0 and 1
    total = (1 - none * q) / p - 1 - periods * none - (periods - 1) / 2 * one
    return max(0.0, total / (1 - none - one))  # 0 at two periods, never a rounded -0


def gap_summary(game: str, segment: Sequence[Draw]) -> dict[int, Gap]:
    """Per number over one gap-free segment; {} without history."""
    if not segment:
        return {}
    seen = appearances(game, segment)
    periods, p = len(seen), PICK / GAMES[game].n
    out = {}
    for column in range(seen.shape[1]):
        at = np.flatnonzero(seen[:, column])
        between = np.diff(at) - 1
        current = int(periods - 1 - at[-1]) if len(at) else periods
        out[column + 1] = Gap(
            current, not len(at), len(between),
            float(between.mean()) if len(between) else None,
            float(np.median(between)) if len(between) else None,
            int(between.max()) if len(between) else None,
            1 - (1 - p) ** (current + 1), current / mean_gap(game))
    return out


def band_of(gaps: np.ndarray) -> np.ndarray:
    """Index into GAP_BANDS of each gap."""
    return np.searchsorted(GAP_BANDS, gaps, side="right") - 1


def band_chances(game: str) -> tuple[float, ...]:
    """Long-run share of drawn numbers whose gap falls in each band."""
    q = 1 - PICK / GAMES[game].n
    edges = [q ** a for a in GAP_BANDS] + [0.0]
    return tuple(low - high for low, high in zip(edges, edges[1:]))


@dataclass(frozen=True)
class TicketGaps:
    total: int                 # sum of the six current gaps
    bands: tuple[int, ...]     # how many of the six fall in each band
    lower_bound: bool          # a number was never seen: total is at least this


def ticket_gaps(game: str, segment: Sequence[Draw], numbers: Collection[int]) -> TicketGaps | None:
    """The gaps a ticket's numbers have now; None without history."""
    tail_counts(game, numbers)  # refuses what is not a set of the game's numbers
    if len(numbers) != PICK:
        raise ValueError(f"a ticket has {PICK} different numbers")
    gaps = gap_summary(game, segment)
    if not gaps:
        return None
    mine = np.array([gaps[x].current for x in sorted(numbers)])
    return TicketGaps(int(mine.sum()), tuple(np.bincount(band_of(mine), minlength=len(GAP_BANDS))
                                             .tolist()), any(gaps[x].never_seen for x in numbers))


def drawn_gaps(game: str, segment: Sequence[Draw]) -> np.ndarray:
    """[judged period, 6] -> the gap each drawn number had just before its draw."""
    seen = appearances(game, segment)
    last = np.full(seen.shape[1], -1)
    out = []
    for t, row in enumerate(seen):
        if (last >= 0).all():
            out.append(t - 1 - last[row])
        last[row] = t
    return np.array(out, dtype=np.int64).reshape(-1, PICK)


@dataclass(frozen=True)
class GapTotals:
    periods: int                       # periods judged
    mean_sum: float | None             # mean over them of the six gaps' sum
    bands: tuple[float, ...] | None    # share of drawn numbers in each band


def gap_totals(game: str, segment: Sequence[Draw]) -> GapTotals:
    gaps = drawn_gaps(game, segment)
    if not len(gaps):
        return GapTotals(0, None, None)
    shares = np.bincount(band_of(gaps.ravel()), minlength=len(GAP_BANDS)) / gaps.size
    return GapTotals(len(gaps), float(gaps.sum(axis=1).mean()), tuple(shares.tolist()))


def tail_sizes(game: str) -> tuple[int, ...]:
    """How many numbers end in 0, 1, ... 9."""
    n = GAMES[game].n
    return tuple(sum(x % TAILS == d for x in range(1, n + 1)) for d in range(TAILS))


@lru_cache(maxsize=4)
def tail_law(game: str) -> np.ndarray:
    """[different tails][most of one tail] -> how many of the C(n,6) tickets."""
    ways = {(0, 0, 0): 1}  # (numbers taken, different tails, most of one tail)
    for size in tail_sizes(game):
        grown: dict[tuple[int, int, int], int] = {}
        for (taken, kinds, most), count in ways.items():
            for j in range(min(size, PICK - taken) + 1):
                key = (taken + j, kinds + (j > 0), max(most, j))
                grown[key] = grown.get(key, 0) + count * comb(size, j)
        ways = grown
    law = np.zeros((PICK + 1, PICK + 1), dtype=np.int64)
    for (taken, kinds, most), count in ways.items():
        if taken == PICK:
            law[kinds, most] += count
    law.setflags(write=False)
    return law


def tail_chances(game: str) -> tuple[float, ...]:
    """P(some drawn number ends in d), per digit."""
    n = GAMES[game].n
    return tuple(1 - comb(n - size, PICK) / comb(n, PICK) for size in tail_sizes(game))


def tail_counts(game: str, numbers: Collection[int]) -> tuple[int, ...]:
    """How many of the numbers end in each digit."""
    n = GAMES[game].n
    if any(type(x) is not int or not 1 <= x <= n for x in numbers) or len(set(numbers)) != len(numbers):
        raise ValueError(f"numbers must be different whole numbers from 1 to {n}")
    return tuple(sum(x % TAILS == d for x in numbers) for d in range(TAILS))


def shared_tails(game: str, ticket: Collection[int], other: Collection[int]) -> int:
    """Digits that both sets of numbers end in."""
    return sum(a > 0 and b > 0 for a, b in zip(tail_counts(game, ticket), tail_counts(game, other)))


def tail_tally(seen: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Membership rows [row, number - 1] of six numbers each -> (rows holding each digit,
    rows with k different tails, rows whose fullest tail holds k). O(rows * n * 10)."""
    digits = np.arange(1, seen.shape[1] + 1) % TAILS
    counts = seen.astype(np.float32) @ (digits[:, None] == np.arange(TAILS)).astype(np.float32)
    kinds = (counts > 0).sum(axis=1)
    return ((counts > 0).sum(axis=0), np.bincount(kinds, minlength=PICK + 1),
            np.bincount(counts.max(axis=1).astype(np.int64), minlength=PICK + 1))


def tail_gaps(game: str, segment: Sequence[Draw]) -> tuple[tuple[int, bool], ...]:
    """Per digit: (periods since a number ending in it was drawn, never seen); () without
    history. 0 = in the latest draw."""
    if not segment:
        return ()
    seen = appearances(game, segment)
    digits = np.arange(1, seen.shape[1] + 1) % TAILS
    out = []
    for d in range(TAILS):
        at = np.flatnonzero(seen[:, digits == d].any(axis=1))
        out.append((int(len(seen) - 1 - at[-1]), False) if len(at) else (len(seen), True))
    return tuple(out)

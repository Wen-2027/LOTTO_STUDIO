"""S07 and S09 extended figures (T-83; SPEC 10, ARCHITECTURE 6.8). Descriptive only.

Gaps. A number is drawn with p = 6/n in every period of a fair game, so the gap before it
next appears is geometric: P(g = i) = p (1-p)^i, mean (1-p)/p, P(g <= x) = 1 - (1-p)^(x+1).
A completed gap lies between two appearances inside the segment; the running one is still
open, so it is reported apart and not averaged in.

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

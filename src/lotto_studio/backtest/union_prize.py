"""Exact chance that at least one of several tickets wins any prize (T-156). Pure, no I/O.

Counted over every outcome of one draw, all equally likely in a fair game: nothing is
sampled. Which hits win is read from the newest table of `domain.prizes`: a ticket with h
first-zone hits wins iff h >= t0, or its special / second number hits and h >= t1.
The chance of one ticket is the same whatever it holds, and the union is never more than
m times it: several tickets change how wins fall together, not the chance of a ticket.

大樂透 (t0 = 3, t1 = 2 = t0 - 1). Outcome (D, s): six numbers D of 49, then s of the other
43. With E = D ∪ {s}, a ticket A has |E ∩ A| = |D ∩ A| + [s ∈ A], so it wins iff
|E ∩ A| >= 3. Every 7-set E stands for exactly 7 outcomes, and 7 C(49,7) = 43 C(49,6):
    wins = 7 (C(49,7) - N(49, 7)),   outcomes = 7 C(49,7).

威力彩 (t0 = 3, t1 = 1). Outcome (D, z): six of 38 and z in 1..8. For a fixed z a ticket
whose second number is z must not hold any number of D, so with U_z the union of those
tickets D comes from the other 38 - |U_z| numbers:
    wins = Σ_z (C(38,6) - N([38] \\ U_z, 6)),   outcomes = 8 C(38,6).

N(ground, k) is the number of k-subsets S of the ground with |S ∩ A_j| < 3 for every j.
(1) The f numbers of the ground held by no ticket are free:
    N(ground, k) = Σ_c C(f, k - c) N(held, c).
(2) The held numbers are cut into halves X and Y. S is good iff S∩X and S∩Y are good and
no ticket j has |S∩X∩A_j| >= l together with |S∩Y∩A_j| >= 3 - l for l = 1 or 2. So the
good subsets of each half are listed, each with the tickets it hits once and twice (64-bit
masks); for every pair of sizes the forbidden pairs are the OR, over j and l, of the rows
(X subsets) crossed with a bitmap of Y subsets, and the good pairs are the zero bits.

Nothing has to be said about overlaps: identical tickets are one bit twice and overlapping
ones share numbers. No ticket: nothing wins. 64 distinct tickets at most (the screen
allows 50).

Cost, u = held numbers (<= n): listing the halves O(Σ_{i<=k} C(u/2, i)), combining
O(m k C(u, <=k) / 64) word operations plus O(m k 2^(u/2)) to pick rows and pack bitmaps;
once for 大樂透, at most nine times (with a smaller ground) for 威力彩.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import comb
from typing import Collection, Sequence

import numpy as np

from ..domain.games import GAMES, PICK
from ..domain.prizes import NO_PRIZE, TABLES, PrizeTable

MAX_DISTINCT = 64  # one bit of a uint64 per ticket
# first-zone hits that win: (special / second number missed, hit). The formulas above need
# exactly these, so another current table is refused rather than counted wrongly.
_THRESHOLDS = {"L": (3, 2), "P": (3, 1)}


@dataclass(frozen=True)
class UnionPrize:
    wins: int      # outcomes in which some ticket wins any prize
    outcomes: int  # all outcomes of one draw

    @property
    def share(self) -> float:
        return self.wins / self.outcomes


def current_table(game: str) -> PrizeTable:
    """The newest table (no end), checked to have the thresholds the counting needs."""
    table = next((t for t in TABLES if t.game == game and t.last_period is None), None)
    if table is None:
        raise ValueError(f"no current prize table for game {game!r}")
    won = table.ranks() != NO_PRIZE
    expected = np.arange(PICK + 1)[:, None] >= np.array(_THRESHOLDS[game])
    if not np.array_equal(won, expected):
        raise ValueError("the current prize table does not fit the exact counting")
    return table


def _subsets(members: list[int], k: int) -> list[tuple[np.ndarray, np.ndarray]]:
    """For each size 0..k, the good subsets of these numbers: (tickets hit >= 1, == 2).

    `members[i]` marks the tickets holding number i. A subset is extended only by numbers
    after its last one; rows stay ordered by last number, so those to extend are a prefix.
    """
    masks = np.array(members, dtype=np.uint64)
    once = twice = np.zeros(1, dtype=np.uint64)
    ends = np.ones(len(masks), dtype=np.int64)  # rows whose last number comes before i
    levels = [(once, twice)]
    for _ in range(k):
        parts, total = [], 0
        next_ends = np.zeros_like(ends)
        for i, mask in enumerate(masks):
            next_ends[i] = total
            end = ends[i]
            keep = (twice[:end] & mask) == 0  # a third hit would make the subset a winner
            low = once[:end][keep]
            parts.append((low | mask, twice[:end][keep] | (low & mask)))
            total += len(low)
        empty = np.empty(0, dtype=np.uint64)
        once = np.concatenate([p[0] for p in parts]) if parts else empty
        twice = np.concatenate([p[1] for p in parts]) if parts else empty
        ends = next_ends
        levels.append((once, twice))
    return levels


def _bitmap(flags: np.ndarray) -> np.ndarray:
    packed = np.packbits(flags)
    return np.pad(packed, (0, -len(packed) % 8)).view(np.uint64)


def _good_pairs(x: tuple[np.ndarray, np.ndarray], y: tuple[np.ndarray, np.ndarray],
                tickets: int) -> int:
    """Pairs (one subset of each half) in which no ticket reaches three."""
    if len(x[0]) > len(y[0]):
        x, y = y, x  # the longer side is the bitmap
    rows, columns = len(x[0]), len(y[0])
    if not rows or not columns:
        return 0
    bad = np.zeros((rows, (columns + 63) // 64), dtype=np.uint64)
    for j in range(tickets):
        bit = np.uint64(1 << j)
        for mine, theirs in ((x[0], y[1]), (x[1], y[0])):  # 1 with 2, 2 with 1
            chosen = np.flatnonzero(mine & bit)
            if len(chosen):
                bad[chosen] |= _bitmap((theirs & bit) != 0)
    return rows * columns - int(np.bitwise_count(bad).sum(dtype=np.int64))


def _count_good(ground: Sequence[int], k: int, tickets: Sequence[frozenset[int]]) -> int:
    """N(ground, k) of the module text."""
    members = [sum(1 << j for j, t in enumerate(tickets) if x in t) for x in ground]
    held = [m for m in members if m]
    free = len(members) - len(held)
    left = _subsets(held[::2], k)
    right = _subsets(held[1::2], k)
    return sum(comb(free, k - a - b) * _good_pairs(left[a], right[b], len(tickets))
               for a in range(k + 1) for b in range(k + 1 - a) if k - a - b <= free)


def _checked(game: str, tickets: Sequence[tuple[Collection[int], int | None]]
             ) -> list[tuple[frozenset[int], int | None]]:
    """The distinct tickets, in first-seen order."""
    spec = GAMES[game]
    out: dict[tuple[frozenset[int], int | None], None] = {}
    for main, second in tickets:
        numbers = frozenset(main)
        if (len(numbers) != PICK or len(main) != PICK
                or any(type(x) is not int or not 1 <= x <= spec.n for x in numbers)):
            raise ValueError(f"a ticket has {PICK} different numbers from 1 to {spec.n}")
        if spec.second_n:
            if type(second) is not int or not 1 <= second <= spec.second_n:
                raise ValueError(f"the second number must be 1 to {spec.second_n}")
        elif second is not None:
            raise ValueError("this game has no second number")
        out[numbers, second] = None
    if len(out) > MAX_DISTINCT:
        raise ValueError(f"at most {MAX_DISTINCT} distinct tickets")
    return list(out)


def union_prize(game: str, tickets: Sequence[tuple[Collection[int], int | None]]) -> UnionPrize:
    """`tickets`: (six first-zone numbers, second-zone number or None for 大樂透)."""
    if game not in _THRESHOLDS:
        raise ValueError(f"unknown game {game!r}")
    current_table(game)
    checked = _checked(game, tickets)
    spec = GAMES[game]
    numbers = range(1, spec.n + 1)
    if not spec.second_n:
        size = PICK + 1  # the six and the special number
        mains = [main for main, _ in checked]
        lose = _count_good(numbers, size, mains) if mains else comb(spec.n, size)
        return UnionPrize(size * (comb(spec.n, size) - lose), size * comb(spec.n, size))
    draws = comb(spec.n, PICK)
    wins, seen = 0, {}
    for z in range(1, spec.second_n + 1):
        same = frozenset().union(*(main for main, second in checked if second == z))
        if same not in seen:
            others = [main for main, second in checked if second != z]
            ground = [x for x in numbers if x not in same]
            seen[same] = draws - _count_good(ground, PICK, others) if checked else 0
        wins += seen[same]
    return UnionPrize(wins, spec.second_n * draws)

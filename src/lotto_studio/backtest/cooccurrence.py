"""The S13 condition rating by incremental counting (T-158; ARCHITECTURE 6.6, 6.9). The same
passed and pi as `condition_ratio.observe`, which counts every combination in every period.

Counting
    Mark the pairs seen together more than cmax times in the last W periods: a graph G on the
    n numbers. A combination passes S13 iff it holds no marked pair, so |F_t| is the number
    of independent 6-sets of G, whatever else the history says.
    Marking one more pair {i,j} removes exactly the independent 6-sets of G that hold both.
    Such a set is {i,j} plus a 4-set with no marked pair inside and no number that is i, j or
    a partner of either. Unmarking adds back the same number, counted without {i,j}. So from
    the empty graph, C(n,6), every sequence of single changes ends at the count of the graph
    reached, in any order.

For each of the C(n,4) 4-sets (211,876 for n=49) the number of marked pairs inside is kept;
one change of the graph reads it once. A period moves one draw out of the window and one in,
so at most 30 pairs change their counts. Time on real data is not measured.
"""
from __future__ import annotations

import math
from dataclasses import replace
from functools import lru_cache
from itertools import combinations
from math import comb
from typing import Callable, Sequence

import numpy as np

from ..domain.games import GAMES, PICK
from ..domain.models import Draw
from ..engine.combos import to_masks
from ..engine.context import build_context, data_gaps
from ..engine.filters import build_predicate
from . import condition_ratio


@lru_cache(maxsize=2)
def _fours(n: int) -> np.ndarray:
    """Bit mask (bit x-1 for number x) of every 4-set of 1..n."""
    out = np.fromiter((1 << a | 1 << b | 1 << c | 1 << d
                       for a, b, c, d in combinations(range(n), 4)), np.uint64, comb(n, 4))
    out.setflags(write=False)
    return out


class Count:
    """How many 6-sets of 1..n hold no marked pair; starts with no pair marked."""

    def __init__(self, n: int) -> None:
        self.free = comb(n, PICK)
        self.marked = np.zeros((n + 1, n + 1), dtype=bool)  # by number; row and column 0 idle
        self._partners = [0] * (n + 1)                       # bit masks
        self._fours = _fours(n)
        self._inside = np.zeros(len(self._fours), dtype=np.int8)  # marked pairs in each 4-set

    def flip(self, i: int, j: int) -> None:
        """Mark the pair of two different numbers, or unmark it if it is marked."""
        pair = 1 << (i - 1) | 1 << (j - 1)
        step = -1 if self.marked[i, j] else 1
        blocked = np.uint64(pair | self._partners[i] | self._partners[j])
        # 4-sets outside `blocked` do not hold i or j, so this is the same with or without {i,j}
        through = np.count_nonzero((self._inside == 0) & ((self._fours & blocked) == 0))
        self.free -= step * int(through)
        self._inside[(self._fours & np.uint64(pair)) == np.uint64(pair)] += step
        self._partners[i] ^= 1 << (j - 1)
        self._partners[j] ^= 1 << (i - 1)
        self.marked[i, j] = self.marked[j, i] = step > 0

    def move_to(self, over: np.ndarray) -> int:
        """Change the marks to the pairs true in `over` (indexed by number, symmetric, the
        diagonal ignored) and return the count."""
        for i, j in np.argwhere(np.triu(over != self.marked, 1)):
            self.flip(int(i), int(j))
        return self.free


def observe(game: str, segment: Sequence[Draw], tick: Callable[[int], None] | None = None,
            start: int = 0) -> condition_ratio.Series:
    """`condition_ratio.observe(game, segment, ("S13",), tick, start)["S13"]`, value for
    value: the pairs and the predicate are the engine's, only pi is counted incrementally."""
    request, n = condition_ratio.request_for(game), GAMES[game].n
    only = {cid: replace(c, enabled=cid == "S13") for cid, c in request.conditions.items()}
    history = tuple(segment)
    passed = np.zeros(len(history), dtype=np.int64)
    share = np.full(len(history), math.nan)
    count = Count(n)
    for t, draw in enumerate(history[start:], start):
        if tick:
            tick(t)
        now = replace(request, history=history[:t])
        if "S13" in data_gaps(now):
            continue
        ctx = build_context(now, only)
        row = np.array([sorted(draw.main)], dtype=np.int16)
        passed[t] = bool(build_predicate("S13", only["S13"], ctx)(row, to_masks(row))[0])
        share[t] = count.move_to(ctx.pair_counts > only["S13"].params["cmax"]) / comb(n, PICK)
    return condition_ratio.Series(passed, share)

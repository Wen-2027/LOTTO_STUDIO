"""Candidate set F and weighted sequential sampling with backtracking / restarts.

A candidate set is a list of seven uint64 mask arrays, bucket k holding the
combinations with k neighbour numbers, so every member of bucket k has weight
(1+beta)**k and no per-row weight array is needed.

Candidate arrays are never copied to remove a ticket: each search level keeps a
sorted list of excluded indices per bucket and samples around them.
"""
from __future__ import annotations

import time
from bisect import insort
from dataclasses import dataclass
from typing import Iterator, Mapping, Sequence

import numpy as np

from ..domain.conditions import Condition
from .combos import iter_chunks, to_masks
from .context import Context
from .filters import build_predicate

Candidates = list[np.ndarray]
Excluded = list[list[int]]        # per bucket, sorted indices
BUCKETS = 7
FIRST_RESTART_BUDGET = 64
FILTER_BLOCK = 1 << 16             # rows per step, caps temporary memory


class LimitHit(Exception):
    def __init__(self, limit: str) -> None:
        super().__init__(limit)
        self.limit = limit


class _Restart(Exception):
    pass


def check_deadline(deadline: float) -> None:
    if time.monotonic() > deadline:
        raise LimitHit("time_limit_ms")


def iter_filtered(conditions: Mapping[str, Condition], ctx: Context, deadline: float,
                  counts: dict[str, int]) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Enumerate C(n,6) in chunks as (chunk, rows passing all enabled filters).

    `counts` receives, per enabled filter, the rows passing that filter alone.
    S01 only re-weights, so it has no filter and no count.
    """
    active = [(cid, build_predicate(cid, c, ctx)) for cid, c in conditions.items()
              if c.enabled and cid != "S01"]
    counts.update((cid, 0) for cid, _ in active)
    for chunk in iter_chunks(ctx.n):
        check_deadline(deadline)
        keep = np.ones(len(chunk), dtype=bool)
        for cid, predicate in active:
            passed = predicate(chunk)
            counts[cid] += int(np.count_nonzero(passed))
            keep &= passed
        yield chunk, keep


def build_candidates(conditions: Mapping[str, Condition], ctx: Context,
                     deadline: float) -> tuple[Candidates, dict[str, int]]:
    """Enumerate C(n,6); return F (bucketed) and the per-condition pass counts."""
    counts: dict[str, int] = {}
    weighted = conditions["S01"].enabled
    neighbour_mask = np.uint64(sum(1 << (int(x) - 1) for x in np.flatnonzero(ctx.neighbours)))
    parts: list[list[np.ndarray]] = [[] for _ in range(BUCKETS)]
    for chunk, keep in iter_filtered(conditions, ctx, deadline, counts):
        masks = to_masks(chunk[keep])
        if not weighted:
            parts[0].append(masks)
            continue
        bucket = np.bitwise_count(masks & neighbour_mask)
        for k in range(BUCKETS):
            parts[k].append(masks[bucket == k])
    result: Candidates = []
    for k in range(BUCKETS):
        result.append(np.concatenate(parts[k]) if parts[k] else np.empty(0, np.uint64))
        parts[k] = []  # release chunk pieces early to cap peak memory
    return result, counts


def size(candidates: Candidates) -> int:
    return sum(len(a) for a in candidates)


def nth_free(rank: int, excluded: Sequence[int]) -> int:
    """Index of the rank-th (0-based) position not listed in the sorted `excluded`."""
    lo, hi = 0, len(excluded)
    while lo < hi:
        mid = (lo + hi) // 2
        if excluded[mid] - mid <= rank:
            lo = mid + 1
        else:
            hi = mid
    return rank + lo


def _pick(candidates: Candidates, excluded: Excluded, factor: float,
          rng: np.random.Generator) -> tuple[int, int]:
    """Draw (bucket, index) among non-excluded rows, proportional to bucket weight."""
    free = [len(a) - len(e) for a, e in zip(candidates, excluded)]
    cumulative = np.cumsum(np.array([c * factor**k for k, c in enumerate(free)]))
    k = int(np.searchsorted(cumulative, rng.random() * cumulative[-1], side="right"))
    if k >= BUCKETS or not free[k]:  # float edge: fall back to last non-empty
        k = max(i for i, c in enumerate(free) if c)
    return k, nth_free(int(rng.integers(free[k])), excluded[k])


def _disjoint_from(candidates: Candidates, excluded: Excluded, mask: np.uint64) -> Candidates:
    """Rows sharing no number with `mask`, minus the excluded ones."""
    child: Candidates = []
    for a, skip in zip(candidates, excluded):
        keep = np.empty(len(a), dtype=bool)
        for start in range(0, len(a), FILTER_BLOCK):
            stop = start + FILTER_BLOCK
            keep[start:stop] = (a[start:stop] & mask) == 0
        keep[skip] = False
        child.append(a[keep])
    return child


@dataclass
class Search:
    m: int
    disjoint: bool
    factor: float
    rng: np.random.Generator
    node_limit: int
    deadline: float
    nodes: int = 0

    def run(self, full: Candidates) -> list[int] | None:
        """Return m masks, or None when the space was exhausted (a proof).

        Raises LimitHit when node_limit / time_limit_ms stops the search first.
        """
        if not self.disjoint:
            return self._without_replacement(full)
        budget = FIRST_RESTART_BUDGET
        while True:
            self._stop_at = min(self.node_limit, self.nodes + budget)
            try:
                return self._descend(full, self.m)
            except _Restart:
                if self.nodes >= self.node_limit:
                    raise LimitHit("node_limit") from None
                budget *= 2

    def _without_replacement(self, full: Candidates) -> list[int] | None:
        """H4 off: any m distinct rows are a solution, so no backtracking is needed."""
        if size(full) < self.m:
            return None
        excluded: Excluded = [[] for _ in full]
        out: list[int] = []
        while len(out) < self.m:
            if self.nodes >= self.node_limit:
                raise LimitHit("node_limit")
            check_deadline(self.deadline)
            self.nodes += 1
            k, i = _pick(full, excluded, self.factor, self.rng)
            insort(excluded[k], i)
            out.append(int(full[k][i]))
        return out

    def _descend(self, candidates: Candidates, remaining: int) -> list[int] | None:
        excluded: Excluded = [[] for _ in candidates]
        while self._can_hold(candidates, excluded, remaining):
            if self.nodes >= self._stop_at:
                raise _Restart
            check_deadline(self.deadline)
            self.nodes += 1
            k, i = _pick(candidates, excluded, self.factor, self.rng)
            mask = candidates[k][i]
            if remaining == 1:
                return [int(mask)]
            rest = self._descend(_disjoint_from(candidates, excluded, mask), remaining - 1)
            if rest is not None:
                return [int(mask), *rest]
            # no solution contains this ticket: exclude it (keeps the search complete)
            insort(excluded[k], i)
        return None

    @staticmethod
    def _can_hold(candidates: Candidates, excluded: Excluded, remaining: int) -> bool:
        """Necessary condition only, so pruning never discards a solution."""
        if size(candidates) - sum(map(len, excluded)) < remaining:
            return False
        if remaining == 1:
            return True
        union = 0
        for a in candidates:
            if len(a):
                union |= int(np.bitwise_or.reduce(a))
        return union.bit_count() >= 6 * remaining

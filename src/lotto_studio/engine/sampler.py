"""Candidate set F and weighted sequential sampling with backtracking / restarts.

A candidate set is a list of seven uint64 mask arrays, bucket k holding the
combinations with k neighbour numbers, so every member of bucket k has weight
(1+beta)**k and no per-row weight array is needed.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Mapping

import numpy as np

from ..domain.conditions import Condition
from .combos import iter_chunks, to_masks
from .context import Context
from .filters import build_predicate

Candidates = list[np.ndarray]
BUCKETS = 7
FIRST_RESTART_BUDGET = 64


class LimitHit(Exception):
    def __init__(self, limit: str) -> None:
        super().__init__(limit)
        self.limit = limit


class _Restart(Exception):
    pass


def check_deadline(deadline: float) -> None:
    if time.monotonic() > deadline:
        raise LimitHit("time_limit_ms")


def build_candidates(conditions: Mapping[str, Condition], ctx: Context,
                     deadline: float) -> tuple[Candidates, dict[str, int]]:
    """Enumerate C(n,6); return F (bucketed) and the per-condition pass counts."""
    active = [(cid, build_predicate(cid, c, ctx)) for cid, c in conditions.items()
              if c.enabled and cid != "S01"]
    counts = {cid: 0 for cid, _ in active}
    weighted = conditions["S01"].enabled
    neighbour_mask = np.uint64(sum(1 << (int(x) - 1) for x in np.flatnonzero(ctx.neighbours)))
    parts: list[list[np.ndarray]] = [[] for _ in range(BUCKETS)]
    for chunk in iter_chunks(ctx.n):
        check_deadline(deadline)
        keep = np.ones(len(chunk), dtype=bool)
        for cid, predicate in active:
            passed = predicate(chunk)
            counts[cid] += int(np.count_nonzero(passed))
            keep &= passed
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


def _pick(candidates: Candidates, factor: float, rng: np.random.Generator) -> tuple[int, int]:
    """Draw (bucket, index) with probability proportional to the bucket weight."""
    weights = np.array([len(a) * factor**k for k, a in enumerate(candidates)])
    cumulative = np.cumsum(weights)
    k = int(np.searchsorted(cumulative, rng.random() * cumulative[-1], side="right"))
    if k >= BUCKETS or not len(candidates[k]):  # float edge: fall back to last non-empty
        k = max(i for i, a in enumerate(candidates) if len(a))
    return k, int(rng.integers(len(candidates[k])))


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
        budget = FIRST_RESTART_BUDGET
        while True:
            self._stop_at = min(self.node_limit, self.nodes + budget)
            try:
                return self._descend(full, self.m)
            except _Restart:
                if self.nodes >= self.node_limit:
                    raise LimitHit("node_limit") from None
                budget *= 2

    def _descend(self, candidates: Candidates, remaining: int) -> list[int] | None:
        while self._can_hold(candidates, remaining):
            if self.nodes >= self._stop_at:
                raise _Restart
            check_deadline(self.deadline)
            self.nodes += 1
            k, i = _pick(candidates, self.factor, self.rng)
            mask = candidates[k][i]
            if remaining == 1:
                return [int(mask)]
            if self.disjoint:
                child = [a[(a & mask) == 0] for a in candidates]
            else:
                child = self._without(candidates, k, i)
            rest = self._descend(child, remaining - 1)
            if rest is not None:
                return [int(mask), *rest]
            del child  # free before copying, to cap peak memory
            # no solution contains this ticket: exclude it (keeps the search complete)
            candidates = self._without(candidates, k, i)
        return None

    @staticmethod
    def _without(candidates: Candidates, k: int, i: int) -> Candidates:
        out = list(candidates)
        out[k] = np.delete(out[k], i)
        return out

    def _can_hold(self, candidates: Candidates, remaining: int) -> bool:
        """Necessary condition only, so pruning never discards a solution."""
        if size(candidates) < remaining:
            return False
        if not self.disjoint or remaining == 1:
            return True
        union = 0
        for a in candidates:
            if len(a):
                union |= int(np.bitwise_or.reduce(a))
        return union.bit_count() >= 6 * remaining

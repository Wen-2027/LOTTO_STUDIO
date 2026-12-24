"""Vectorised predicates for S02-S14: (rows, 6) ascending int16 -> bool mask."""
from __future__ import annotations

from itertools import combinations
from typing import Callable

import numpy as np

from ..domain.conditions import Condition
from .context import Context

Predicate = Callable[[np.ndarray], np.ndarray]
_PAIRS = tuple(combinations(range(6), 2))


def _within(values: np.ndarray, bounds: object) -> np.ndarray:
    lo, hi = bounds  # type: ignore[misc]
    return (values >= lo) & (values <= hi)


def _count(chunk: np.ndarray, flags: np.ndarray) -> np.ndarray:
    return flags[chunk].sum(axis=1, dtype=np.int8)


def longest_run(chunk: np.ndarray) -> np.ndarray:
    run = np.ones(len(chunk), dtype=np.int8)
    best = run.copy()
    for i in range(5):  # fixed 5 gaps, not a loop over rows
        run = np.where(chunk[:, i + 1] - chunk[:, i] == 1, run + 1, 1).astype(np.int8)
        np.maximum(best, run, out=best)
    return best


def ac_value(chunk: np.ndarray) -> np.ndarray:
    seen = np.zeros(len(chunk), dtype=np.uint64)
    for i, j in _PAIRS:
        seen |= np.left_shift(np.uint64(1), (chunk[:, j] - chunk[:, i]).astype(np.uint64))
    return np.bitwise_count(seen).astype(np.int8) - 5


def max_same_tail(chunk: np.ndarray) -> np.ndarray:
    tail = chunk % 10
    return (tail[:, :, None] == tail[:, None, :]).sum(axis=2, dtype=np.int8).max(axis=1)


def _sections(chunk: np.ndarray, u: int, v: int) -> np.ndarray:
    section = np.minimum((chunk - 1) // 10, 4)
    counts = np.stack([(section == s).sum(axis=1, dtype=np.int8) for s in range(5)], axis=1)
    return (counts.max(axis=1) <= u) & ((counts > 0).sum(axis=1) >= v)


def _cooccurrence(chunk: np.ndarray, bad: np.ndarray) -> np.ndarray:
    hit = np.zeros(len(chunk), dtype=bool)
    for i, j in _PAIRS:
        hit |= bad[chunk[:, i], chunk[:, j]]
    return ~hit


def build_predicate(cid: str, condition: Condition, ctx: Context) -> Predicate:
    """S01 only re-weights and therefore has no predicate."""
    p = condition.params
    numbers = np.arange(ctx.n + 1)
    if cid == "S02":
        odd = numbers % 2 == 1
        return lambda c: _within(_count(c, odd), p["range"])
    if cid == "S03":
        return lambda c: _within(c.sum(axis=1, dtype=np.int16), p["range"])
    if cid == "S04":
        return lambda c: longest_run(c) <= p["c"]
    if cid == "S05":
        big = numbers > p["tau"]
        return lambda c: _within(_count(c, big), p["range"])
    if cid == "S06":
        return lambda c: (_within(_count(c, ctx.hot), p["hot_range"])
                          & _within(_count(c, ctx.cold), p["cold_range"]))
    if cid == "S07":
        return lambda c: _within(_count(c, ctx.missing), p["range"])
    if cid == "S08":
        return lambda c: _within(ac_value(c), p["range"])
    if cid == "S09":
        return lambda c: max_same_tail(c) <= p["M"]
    if cid == "S10":
        return lambda c: _sections(c, int(p["u"]), int(p["v"]))
    if cid == "S11":
        return lambda c: _within(c[:, 5] - c[:, 0], p["range"])
    if cid == "S12":
        def gaps(c: np.ndarray) -> np.ndarray:
            delta = np.diff(c, axis=1)
            return (delta.min(axis=1) >= p["p"]) & (delta.max(axis=1) <= p["q"])
        return gaps
    if cid == "S13":
        assert ctx.pair_counts is not None
        bad = ctx.pair_counts > p["cmax"]
        return lambda c: _cooccurrence(c, bad)
    if cid == "S14":
        return lambda c: _within(_count(c, ctx.previous), p["range"])
    raise ValueError(f"no predicate for {cid}")

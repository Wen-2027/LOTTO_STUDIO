"""Vectorised predicates for S02-S14: (rows, 6) int16 + uint64 masks -> bool mask.

Category conditions work on the bit masks (popcount), which is several times
faster than indexing per column.
"""
from __future__ import annotations

from typing import Callable

import numpy as np

from ..domain.conditions import Condition
from ..domain.games import PICK
from .combos import to_masks
from .context import Context

Predicate = Callable[[np.ndarray, np.ndarray], np.ndarray]
# Rows a predicate works on at a time. Every predicate judges each row by itself, so the
# step changes no result; it keeps the temporary arrays small enough to be reused and to
# stay in the processor's cache, which is much faster than one pass over a whole block.
STEP_ROWS = 32_768


def _within(values: np.ndarray, bounds: object) -> np.ndarray:
    lo, hi = bounds  # type: ignore[misc]
    return (values >= lo) & (values <= hi)


def mask_of(numbers: np.ndarray) -> np.uint64:
    """uint64 with bit x-1 set for every number x in `numbers`."""
    return np.uint64(sum(1 << (int(x) - 1) for x in numbers))


def _hits(masks: np.ndarray, category: np.uint64) -> np.ndarray:
    return np.bitwise_count(masks & category)


def short_runs(masks: np.ndarray, c: int) -> np.ndarray:
    """True where no c+1 consecutive numbers are present."""
    run = masks
    for i in range(1, c + 1):
        run = run & (masks >> np.uint64(i))
    return run == 0


def ac_value(chunk: np.ndarray, masks: np.ndarray | None = None) -> np.ndarray:
    """`masks` are the rows of `chunk` as bit masks, built here when not given.

    Shifting a row's mask down by one of its numbers a leaves bit d-1 set for every
    difference d to a larger number, so the union over the numbers is the set of all
    differences.
    """
    if masks is None:
        masks = to_masks(chunk)
    seen = masks >> chunk[:, 0].astype(np.uint64)
    for i in range(1, PICK - 1):
        seen |= masks >> chunk[:, i].astype(np.uint64)
    return np.bitwise_count(seen).astype(np.int8) - 5


def _same_tail(n: int, limit: int) -> Predicate:
    digits = [mask_of(np.arange(d or 10, n + 1, 10)) for d in range(10)]

    def predicate(chunk: np.ndarray, masks: np.ndarray) -> np.ndarray:
        held = np.empty_like(masks)          # one buffer for every digit
        count = np.empty(len(masks), dtype=np.uint8)
        most = np.zeros(len(masks), dtype=np.uint8)
        for digit in digits:
            np.bitwise_and(masks, digit, out=held)
            np.maximum(most, np.bitwise_count(held, out=count), out=most)
        return most <= limit
    return predicate


def _sections(n: int, u: int, v: int) -> Predicate:
    numbers = np.arange(1, n + 1)
    sections = [mask_of(numbers[np.minimum((numbers - 1) // 10, 4) == s]) for s in range(5)]

    def predicate(chunk: np.ndarray, masks: np.ndarray) -> np.ndarray:
        held = np.empty_like(masks)
        count = np.empty(len(masks), dtype=np.uint8)
        most = np.zeros(len(masks), dtype=np.uint8)
        used = np.zeros(len(masks), dtype=np.uint8)
        for section in sections:
            np.bitwise_and(masks, section, out=held)
            np.bitwise_count(held, out=count)
            np.maximum(most, count, out=most)
            used += count > 0
        return (most <= u) & (used >= v)
    return predicate


def _cooccurrence(bad: np.ndarray) -> Predicate:
    """`bad[i, j]` marks pairs seen together too often (the diagonal is ignored)."""
    partners = np.array([0] + [int(mask_of(np.flatnonzero(bad[i, 1:]) + 1)) & ~(1 << (i - 1))
                               for i in range(1, len(bad))], dtype=np.uint64)

    def predicate(chunk: np.ndarray, masks: np.ndarray) -> np.ndarray:
        # every number is in 1..n, so clipping never applies; it only skips the check
        hit = partners.take(chunk[:, 0], mode="clip")
        for i in range(1, PICK):
            hit |= partners.take(chunk[:, i], mode="clip")
        hit &= masks
        return hit == 0
    return predicate


def _in_steps(predicate: Predicate) -> Predicate:
    def stepped(chunk: np.ndarray, masks: np.ndarray) -> np.ndarray:
        if len(masks) <= STEP_ROWS:
            return predicate(chunk, masks)
        keep = np.empty(len(masks), dtype=bool)
        for start in range(0, len(masks), STEP_ROWS):
            stop = start + STEP_ROWS
            keep[start:stop] = predicate(chunk[start:stop], masks[start:stop])
        return keep
    return stepped


def build_predicate(cid: str, condition: Condition, ctx: Context) -> Predicate:
    """S01 only re-weights and therefore has no predicate."""
    return _in_steps(_row_predicate(cid, condition, ctx))


def _row_predicate(cid: str, condition: Condition, ctx: Context) -> Predicate:
    p = condition.params
    numbers = np.arange(1, ctx.n + 1)

    def category(flags: np.ndarray) -> np.uint64:
        return mask_of(np.flatnonzero(flags))

    def counted(members: np.uint64, bounds: object) -> Predicate:
        return lambda c, m: _within(_hits(m, members), bounds)

    if cid == "S02":
        return counted(mask_of(numbers[numbers % 2 == 1]), p["range"])
    if cid == "S03":
        return lambda c, m: _within(c.sum(axis=1, dtype=np.int16), p["range"])
    if cid == "S04":
        return lambda c, m: short_runs(m, int(p["c"]))
    if cid == "S05":
        big = mask_of(numbers[numbers > p["tau"]])
        allowed = np.isin(np.arange(PICK + 1), p["big"])
        return lambda c, m: allowed.take(_hits(m, big), mode="clip")
    if cid == "S06":
        hot = counted(category(ctx.hot), p["hot_range"])
        cold = counted(category(ctx.cold), p["cold_range"])
        return lambda c, m: hot(c, m) & cold(c, m)
    if cid == "S07":
        return counted(category(ctx.missing), p["range"])
    if cid == "S08":
        return lambda c, m: _within(ac_value(c, m), p["range"])
    if cid == "S09":
        return _same_tail(ctx.n, int(p["M"]))
    if cid == "S10":
        return _sections(ctx.n, int(p["u"]), int(p["v"]))
    if cid == "S11":
        return lambda c, m: _within(c[:, 5] - c[:, 0], p["range"])
    if cid == "S12":
        def gaps(c: np.ndarray, m: np.ndarray) -> np.ndarray:
            keep = np.ones(len(c), dtype=bool)
            for i in range(PICK - 1):
                keep &= _within(c[:, i + 1] - c[:, i], (p["p"], p["q"]))
            return keep
        return gaps
    if cid == "S13":
        assert ctx.pair_counts is not None
        return _cooccurrence(ctx.pair_counts > p["cmax"])
    if cid == "S14":
        return counted(category(ctx.previous), p["range"])
    raise ValueError(f"no predicate for {cid}")

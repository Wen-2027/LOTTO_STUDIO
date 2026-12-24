"""Chunked exhaustive enumeration of C(n, 6) in lexicographic order."""
from __future__ import annotations

from functools import lru_cache
from itertools import chain, combinations
from math import comb
from typing import Iterator

import numpy as np

CHUNK_ROWS = 262_144


@lru_cache(maxsize=2)
def _tails(size: int) -> tuple[np.ndarray, np.ndarray]:
    """All 4-subsets of range(size), lexicographic, as numbers and as bit masks.

    About 0.7 MB + 1.4 MB for size 47.
    """
    flat = np.fromiter(chain.from_iterable(combinations(range(size), 4)),
                       dtype=np.uint8, count=comb(size, 4) * 4)
    table = flat.reshape(-1, 4)
    masks = to_masks(table.astype(np.int16) + 1)
    table.setflags(write=False)
    masks.setflags(write=False)
    return table, masks


def iter_blocks(n: int, chunk_rows: int = CHUNK_ROWS) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Yield (numbers int16 (rows, 6) ascending, uint64 masks) covering C(n, 6) once.

    For a prefix (a1, a2) the remaining four numbers come from a2+1..n, which is
    exactly a suffix of the lexicographic 4-subset table. Block boundaries depend
    only on (n, chunk_rows), so per-block bitmaps can be cached.
    """
    size = n - 2
    tails, tail_masks = _tails(size)
    shift = np.uint64(n - size)
    parts: list[np.ndarray] = []
    masks: list[np.ndarray] = []
    rows = 0
    for a1 in range(1, n - 4):
        for a2 in range(a1 + 1, n - 3):
            count = comb(n - a2, 4)
            part = np.empty((count, 6), dtype=np.int16)
            part[:, 0] = a1
            part[:, 1] = a2
            part[:, 2:] = tails[-count:]
            part[:, 2:] += n - size + 1
            parts.append(part)
            prefix = np.uint64(1 << (a1 - 1) | 1 << (a2 - 1))
            masks.append(np.left_shift(tail_masks[-count:], shift) | prefix)
            rows += count
            if rows >= chunk_rows:
                yield np.concatenate(parts), np.concatenate(masks)
                parts, masks, rows = [], [], 0
    if parts:
        yield np.concatenate(parts), np.concatenate(masks)


def iter_chunks(n: int, chunk_rows: int = CHUNK_ROWS) -> Iterator[np.ndarray]:
    for chunk, _ in iter_blocks(n, chunk_rows):
        yield chunk


def to_masks(chunk: np.ndarray) -> np.ndarray:
    """Encode each row as a uint64 with bit x-1 set for every number x."""
    shifted = np.left_shift(np.uint64(1), (chunk - 1).astype(np.uint64))
    return np.bitwise_or.reduce(shifted, axis=1)


def from_mask(mask: int) -> tuple[int, ...]:
    return tuple(i + 1 for i in range(64) if mask >> i & 1)

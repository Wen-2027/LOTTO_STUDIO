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


def iter_blocks(n: int, chunk_rows: int = CHUNK_ROWS, numbers: bool = True
                ) -> Iterator[tuple[np.ndarray | None, np.ndarray]]:
    """Yield (numbers int16 (rows, 6) ascending, uint64 masks) covering C(n, 6) once.

    For a prefix (a1, a2) the remaining four numbers come from a2+1..n, which is
    exactly a suffix of the lexicographic 4-subset table. Block boundaries depend
    only on (n, chunk_rows), so per-block bitmaps can be cached. The numbers are in
    column-major order: the filters work column by column, and only contiguous
    columns are vectorised. numbers=False yields None in place of the numbers, for a
    caller that only reads the masks.
    """
    size = n - 2
    tails, tail_masks = _tails(size)
    columns = np.asfortranarray(tails, dtype=np.int16) + (n - size + 1) if numbers else None
    shifted = np.left_shift(tail_masks, np.uint64(n - size))
    for prefixes, rows in _block_prefixes(n, chunk_rows):
        chunk = np.empty((rows, 6), dtype=np.int16, order="F") if numbers else None
        masks = np.empty(rows, dtype=np.uint64)
        start = 0
        for a1, a2, count in prefixes:
            stop = start + count
            if chunk is not None:
                chunk[start:stop, 0] = a1
                chunk[start:stop, 1] = a2
                chunk[start:stop, 2:] = columns[-count:]
            np.bitwise_or(shifted[-count:], np.uint64(1 << (a1 - 1) | 1 << (a2 - 1)),
                          out=masks[start:stop])
            start = stop
        yield chunk, masks


def _block_prefixes(n: int, chunk_rows: int
                    ) -> Iterator[tuple[list[tuple[int, int, int]], int]]:
    """((a1, a2, rows) of each prefix in a block, rows of the block)."""
    prefixes: list[tuple[int, int, int]] = []
    rows = 0
    for a1 in range(1, n - 4):
        for a2 in range(a1 + 1, n - 3):
            count = comb(n - a2, 4)
            prefixes.append((a1, a2, count))
            rows += count
            if rows >= chunk_rows:
                yield prefixes, rows
                prefixes, rows = [], 0
    if prefixes:
        yield prefixes, rows


def iter_chunks(n: int, chunk_rows: int = CHUNK_ROWS) -> Iterator[np.ndarray]:
    for chunk, _ in iter_blocks(n, chunk_rows):
        yield chunk


def to_masks(chunk: np.ndarray) -> np.ndarray:
    """Encode each row as a uint64 with bit x-1 set for every number x."""
    shifted = np.left_shift(np.uint64(1), (chunk - 1).astype(np.uint64))
    return np.bitwise_or.reduce(shifted, axis=1)


def from_mask(mask: int) -> tuple[int, ...]:
    return tuple(i + 1 for i in range(64) if mask >> i & 1)

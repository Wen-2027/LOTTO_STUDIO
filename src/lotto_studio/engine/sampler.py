"""Candidate set F and weighted sequential sampling with backtracking / restarts.

A candidate set is a list of uint64 mask arrays ("buckets") with one weight per
bucket, so no per-row weight array is needed. With S01 a ticket weighs
(1+beta)**neighbours * (1+beta_prev)**repeats.

Candidate arrays are never copied to remove a ticket: each search level keeps a
sorted list of excluded indices per bucket and samples around them.
"""
from __future__ import annotations

import time
from bisect import insort
from dataclasses import dataclass, field
from typing import Callable, Iterator, Mapping, Sequence

import numpy as np

from ..domain.conditions import Condition
from ..domain.games import PICK
from .combos import iter_blocks
from .context import Context
from .filters import Predicate, build_predicate, mask_of

Candidates = list[np.ndarray]
Excluded = list[list[int]]        # per bucket, sorted indices
FIRST_RESTART_BUDGET = 64
FILTER_BLOCK = 1 << 16             # rows per step, caps temporary memory
UNION_BLOCK = 1 << 14              # rows per step while collecting the numbers still held
# Filters whose predicate reads only the pool size and its own params, never the history
# or the previous draw, so a pass bitmap is the same for every period. Only these may be
# shared between requests.
HISTORY_FREE = frozenset({"S02", "S03", "S04", "S05", "S08", "S09", "S10", "S11", "S12"})
# one fixed set of settings and its relax steps needs at most 31 (about 1.75 MB each, C(49,6))
SHARED_MAX_ENTRIES = 32
# What the process keeps for later requests: the default filters of both games take
# about 19 MB, on a host whose lowest memory is 690 MB.
PROCESS_MAX_BYTES = 24 * 2**20

# (condition, per-block pass bitmaps, rows passing)
_Entry = tuple[Condition, list[np.ndarray], int]
# owned by a caller that makes many requests; see CandidateBuilder
SharedBitmaps = dict[tuple[object, ...], _Entry]


class RecentBitmaps(SharedBitmaps):
    """Shared bitmaps for the life of the process: the least recently used go first.

    Bounded by PROCESS_MAX_BYTES and kept below SHARED_MAX_ENTRIES, so that there is
    always room for the newest settings. Only used while holding the engine lock.
    """

    def get(self, key, default=None):
        entry = self.pop(key, None)
        if entry is None:
            return default
        super().__setitem__(key, entry)      # now the most recently used
        return entry

    def __setitem__(self, key, entry) -> None:
        super().__setitem__(key, entry)
        held = sum(block.nbytes for kept in self.values() for block in kept[1])
        while self and (held > PROCESS_MAX_BYTES or len(self) >= SHARED_MAX_ENTRIES):
            held -= sum(block.nbytes for block in self.pop(next(iter(self)))[1])


PROCESS_BITMAPS = RecentBitmaps()


class LimitHit(Exception):
    def __init__(self, limit: str) -> None:
        super().__init__(limit)
        self.limit = limit


class _Restart(Exception):
    pass


class _NoMore(Exception):
    """Fewer rows than tickets: no other choice of covering tickets can help."""


def check_deadline(deadline: float) -> None:
    if time.monotonic() > deadline:
        raise LimitHit("time_limit_ms")


def _active(conditions: Mapping[str, Condition], ctx: Context) -> list[tuple[str, Predicate]]:
    return [(cid, build_predicate(cid, c, ctx)) for cid, c in conditions.items()
            if c.enabled and cid != "S01"]


def iter_filtered(conditions: Mapping[str, Condition], ctx: Context, deadline: float,
                  counts: dict[str, int]) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Enumerate C(n,6) in chunks as (chunk, rows passing all enabled filters).

    Keeps nothing between chunks. `counts` receives, per enabled filter, the rows
    passing that filter alone. S01 only re-weights: no filter and no count.
    """
    active = _active(conditions, ctx)
    counts.update((cid, 0) for cid, _ in active)
    for chunk, masks in iter_blocks(ctx.n):
        check_deadline(deadline)
        keep = np.ones(len(chunk), dtype=bool)
        for cid, predicate in active:
            passed = predicate(chunk, masks)
            counts[cid] += int(np.count_nonzero(passed))
            keep &= passed
        yield chunk, keep


def _buckets(conditions: Mapping[str, Condition], ctx: Context
             ) -> tuple[list[float], np.ndarray, np.uint64, np.uint64]:
    """S01 bucket weights, the (neighbours, repeats) -> bucket lookup and both masks."""
    s01 = conditions["S01"]
    beta = float(s01.params["beta"]) if s01.enabled else 0.0
    beta_prev = float(s01.params["beta_prev"]) if s01.enabled else 0.0
    weights: list[float] = []
    lookup = np.zeros((PICK + 1) ** 2, dtype=np.uint8)
    for k in range(PICK + 1):
        for j in range(PICK + 1 - k):
            weight = (1.0 + beta) ** k * (1.0 + beta_prev) ** j
            if weight not in weights:
                weights.append(weight)
            lookup[k * (PICK + 1) + j] = weights.index(weight)
    return (weights, lookup, mask_of(np.flatnonzero(ctx.neighbours)),
            mask_of(np.flatnonzero(ctx.previous)))


@dataclass
class Candidate:
    """F for one set of conditions."""
    buckets: Candidates
    weights: list[float]
    counts: dict[str, int]           # rows passing each enabled filter alone
    bits: list[np.ndarray]           # packed membership of F over C(n,6), per block

    def same_rows(self, bits: list[np.ndarray]) -> bool:
        """Whether F holds exactly the rows marked in another candidate's `bits`."""
        return all(np.array_equal(a, b) for a, b in zip(self.bits, bits))


class CandidateBuilder:
    """Builds F, caching each condition's pass bitmap (np.packbits) for one request.

    A relaxation step therefore evaluates only the condition it changed. At most two
    bitmaps per condition are held (about 1.75 MB each for C(49,6)): the first
    version seen, which going back to an earlier stage mostly needs, and the latest.

    `shared` (optional) outlives the request and holds HISTORY_FREE filters only, keyed
    by pool size, condition ID and the whole Condition value, up to SHARED_MAX_ENTRIES.
    It changes how fast F is built, never which rows F holds.
    """

    def __init__(self, ctx: Context, shared: SharedBitmaps | None = None,
                 banned: int = 0, required: int = 0) -> None:
        self.ctx = ctx
        self.shared = shared
        # masks of numbers no row may hold / every row must hold (SPEC 11)
        self.banned, self.required = np.uint64(banned), np.uint64(required)
        self._first: dict[str, _Entry] = {}
        self._latest: dict[str, _Entry] = {}

    def _shared_key(self, cid: str, c: Condition) -> tuple[object, ...]:
        return self.ctx.n, cid, c.enabled, c.locked, tuple(sorted(c.params.items()))

    def _cached(self, cid: str, condition: Condition) -> _Entry | None:
        for store in (self._first, self._latest):
            entry = store.get(cid)
            if entry is not None and entry[0] == condition:
                return entry
        if self.shared is not None and cid in HISTORY_FREE:
            return self.shared.get(self._shared_key(cid, condition))
        return None

    def build(self, conditions: Mapping[str, Condition], deadline: float) -> Candidate:
        ctx = self.ctx
        active = [cid for cid, c in conditions.items() if c.enabled and cid != "S01"]
        known = {cid: self._cached(cid, conditions[cid]) for cid in active}
        stale = {cid: conditions[cid] for cid in active if known[cid] is None}
        predicates = _active(stale, ctx)
        fresh: dict[str, list[np.ndarray]] = {cid: [] for cid in stale}
        passed_rows = dict.fromkeys(stale, 0)
        weights, lookup, near, repeat = _buckets(conditions, ctx)
        parts: list[list[np.ndarray]] = [[] for _ in weights]
        bits: list[np.ndarray] = []
        # the numbers as columns are only for predicates still to be evaluated
        blocks = iter_blocks(ctx.n, numbers=bool(predicates))
        for index, (chunk, masks) in enumerate(blocks):
            check_deadline(deadline)
            for cid, predicate in predicates:
                passed = predicate(chunk, masks)
                passed_rows[cid] += int(np.count_nonzero(passed))
                fresh[cid].append(np.packbits(passed))
            combined = np.full((len(masks) + 7) // 8, 255, dtype=np.uint8)
            for cid in active:
                entry = known[cid]
                combined &= (fresh[cid] if entry is None else entry[1])[index]
            keep = np.unpackbits(combined, count=len(masks)).view(bool)
            if self.banned:
                keep &= (masks & self.banned) == 0
            if self.required:
                keep &= (masks & self.required) == self.required
            bits.append(np.packbits(keep))
            selected = masks[keep]
            if len(weights) == 1:
                parts[0].append(selected)
                continue
            bucket = lookup.take(np.bitwise_count(selected & near) * np.uint8(PICK + 1)
                                 + np.bitwise_count(selected & repeat), mode="clip")
            filled = np.bincount(bucket, minlength=len(weights))
            for k in range(len(weights)):
                if filled[k]:           # most high-weight buckets are empty in a block
                    parts[k].append(selected.compress(bucket == k))
        for cid, condition in stale.items():
            entry = known[cid] = (condition, fresh[cid], passed_rows[cid])
            if self._first.setdefault(cid, entry) is not entry:
                self._latest[cid] = entry
            # reached only after a whole pass, so a stopped build shares nothing
            if (self.shared is not None and cid in HISTORY_FREE
                    and len(self.shared) < SHARED_MAX_ENTRIES):
                for block in entry[1]:
                    block.setflags(write=False)
                self.shared[self._shared_key(cid, condition)] = entry
        buckets: Candidates = []
        for k in range(len(weights)):
            buckets.append(np.concatenate(parts[k]) if parts[k] else np.empty(0, np.uint64))
            parts[k] = []  # release chunk pieces early to cap peak memory
        counts = {cid: known[cid][2] for cid in active}  # type: ignore[index]
        return Candidate(buckets, weights, counts, bits)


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


def _pick(candidates: Candidates, excluded: Excluded, weights: Sequence[float],
          rng: np.random.Generator) -> tuple[int, int]:
    """Draw (bucket, index) among non-excluded rows, proportional to bucket weight."""
    free = [len(a) - len(e) for a, e in zip(candidates, excluded)]
    cumulative = np.cumsum(np.array([c * w for c, w in zip(free, weights)]))
    k = int(np.searchsorted(cumulative, rng.random() * cumulative[-1], side="right"))
    if k >= len(free) or not free[k]:  # float edge: fall back to last non-empty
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
    weights: Sequence[float]
    rng: np.random.Generator
    node_limit: int
    deadline: float
    nodes: int = 0                   # starts at the number the request already used
    best: list[int] = field(default_factory=list)  # longest valid set of tickets seen
    on_node: Callable[[], None] = lambda: None     # called once per search node
    cover: int = 0                   # numbers the m tickets must hold between them
    at_least: int = 0                # shorter chains are no answer (second-zone numbers)

    def run(self, full: Candidates) -> list[int] | None:
        """Return m masks, or None when the space was exhausted (a proof).

        Raises LimitHit when node_limit / time_limit_ms stops the search first.
        """
        if not self.disjoint and not self.cover:
            return self._without_replacement(full)
        budget = FIRST_RESTART_BUDGET
        while True:
            self._stop_at = min(self.node_limit, self.nodes + budget)
            try:
                if self.cover:
                    return self._cover(full, self.m, [], self.cover)
                return self._descend(full, self.m, [])
            except _NoMore:
                return None
            except _Restart:
                if self.nodes >= self.node_limit:
                    raise LimitHit("node_limit") from None
                budget *= 2

    def _keep(self, chain: list[int]) -> None:
        if len(chain) > len(self.best) and len(chain) >= self.at_least:
            self.best = list(chain)

    def _cover(self, candidates: Candidates, remaining: int, chain: list[int],
               needed: int) -> list[int] | None:
        """Tickets that between them hold `needed`; chains that do not are never kept.

        Some ticket still to come holds the lowest needed number, and tickets have no
        order, so trying every candidate that holds it next keeps the search complete.
        """
        first = np.uint64(needed & -needed)
        floor = max(1, needed.bit_count() - PICK * (remaining - 1))
        share = max(floor, -(-needed.bit_count() // remaining))   # an even share, tried first
        want = np.uint64(needed)
        if self.disjoint and not self._can_hold(candidates, [[] for _ in candidates], remaining):
            return None
        used = [] if self.disjoint else list(chain)     # rows not to take again
        while True:
            pool = [a[((a & first) != 0) & (np.bitwise_count(a & want) >= floor)]
                    for a in candidates]
            if used:
                gone = np.array(used, dtype=np.uint64)
                pool = [a[~np.isin(a, gone)] for a in pool]
            if not size(pool):
                return None
            # order only, not a filter: once no such ticket is left, all the others follow
            even = [a[np.bitwise_count(a & want) >= share] for a in pool]
            if size(even):
                pool = even
            del even
            if self.nodes >= self._stop_at:
                raise _Restart
            check_deadline(self.deadline)
            self.on_node()
            self.nodes += 1
            k, i = _pick(pool, [[] for _ in pool], self.weights, self.rng)
            mask = int(pool[k][i])
            del pool                      # one pool at a time, however deep the chain
            longer, left = [*chain, mask], needed & ~mask
            if not left:
                self._keep(longer)
            if remaining == 1:
                return [mask]             # floor made this ticket hold all that was left
            child = (_disjoint_from(candidates, [[] for _ in candidates], np.uint64(mask))
                     if self.disjoint else candidates)
            if left:
                rest = self._cover(child, remaining - 1, longer, left)
            elif self.disjoint:
                rest = self._descend(child, remaining - 1, longer)
            else:
                every = self._without_replacement(child, longer)
                if every is None and size(child) < self.m:
                    raise _NoMore
                rest = None if every is None else every[len(longer):]
            if rest is not None:
                return [mask, *rest]
            used.append(mask)     # no solution from here takes this ticket

    def _without_replacement(self, full: Candidates,
                             start: Sequence[int] = ()) -> list[int] | None:
        """H4 off: any m distinct rows are a solution, so no backtracking is needed.

        With fewer than m rows every row is taken into `best`, the exact maximum.
        """
        wanted = min(self.m, size(full))
        excluded: Excluded = [[] for _ in full]
        for mask in start:                # rows already in hand are not drawn again
            for a, skip in zip(full, excluded):
                for i in np.flatnonzero(a == np.uint64(mask)):
                    insort(skip, int(i))
        out: list[int] = list(start)
        while len(out) < wanted:
            if self.nodes >= self.node_limit:
                raise LimitHit("node_limit")
            check_deadline(self.deadline)
            self.nodes += 1
            k, i = _pick(full, excluded, self.weights, self.rng)
            insort(excluded[k], i)
            out.append(int(full[k][i]))
            self._keep(out)
        return out if len(out) == self.m else None

    def _descend(self, candidates: Candidates, remaining: int,
                 chain: list[int]) -> list[int] | None:
        excluded: Excluded = [[] for _ in candidates]
        while self._can_hold(candidates, excluded, remaining):
            if self.nodes >= self._stop_at:
                raise _Restart
            check_deadline(self.deadline)
            self.on_node()
            self.nodes += 1
            k, i = _pick(candidates, excluded, self.weights, self.rng)
            mask = candidates[k][i]
            longer = [*chain, int(mask)]
            self._keep(longer)
            if remaining == 1:
                return [int(mask)]
            rest = self._descend(_disjoint_from(candidates, excluded, mask), remaining - 1, longer)
            if rest is not None:
                return [int(mask), *rest]
            # no solution contains this ticket: exclude it (keeps the search complete)
            insort(excluded[k], i)
        # pruned before any pick: this level may still extend the longest set by one
        if len(chain) >= len(self.best) and size(candidates):
            k, i = _pick(candidates, [[] for _ in candidates], self.weights, self.rng)
            self._keep([*chain, int(candidates[k][i])])
        return None

    @staticmethod
    def _can_hold(candidates: Candidates, excluded: Excluded, remaining: int) -> bool:
        """Necessary condition only, so pruning never discards a solution."""
        if size(candidates) - sum(map(len, excluded)) < remaining:
            return False
        if remaining == 1:
            return True
        union = 0
        for a in candidates:                     # stop as soon as enough numbers are seen
            for start in range(0, len(a), UNION_BLOCK):
                union |= int(np.bitwise_or.reduce(a[start:start + UNION_BLOCK]))
                if union.bit_count() >= PICK * remaining:
                    return True
        return False

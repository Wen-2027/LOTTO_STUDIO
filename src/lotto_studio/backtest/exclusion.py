"""Exclusion rules X01-X10 and their sequential test (T-83; ARCHITECTURE 6.2-6.5, 6.7, 6.9).

Registered before any drawn value was looked at. Nothing here changes a ticket's chance of
winning, and no rule is applied to a selection from this module: it only says what a rule
left out, or would leave out of the next draw.

Causality: row t of every mask uses the draws before t only. A mask is computed for one
verified segment; a gap ends a segment, so run a gap-free segment at a time.

H0: each draw is 6 of n at random, independent of the past. With k numbers excluded and h
of them drawn,  P(h=j) = C(k,j) C(n-k,6-j) / C(n,6).  Against "excluded numbers come up
less often" (odds ratio theta < 1, Fisher's noncentral hypergeometric)
    q(j) = C(k,j) C(n-k,6-j) theta^j / Z(theta,k),   Z = sum_i C(k,i) C(n-k,6-i) theta^i
so the likelihood ratio of one period is  L = theta^h C(n,6) / Z(theta,k),  and
E0[L | past] = sum_j P(h=j) L(j) = Z / Z = 1. The product M_T is a non-negative
martingale from 1, so by Ville P0(exists T: M_T >= c) <= 1/c, however often one looks and
however k moves with the past. A mean of martingales is one too (three thetas).

The totals of that test are kept by `Tally`, which can be fed in blocks (exclusion_state).

Cost: O(T * n * w) for the masks of one rule (w: its window), O(T) for the test.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from math import comb
from typing import Mapping, Sequence

import numpy as np

from ..domain.games import GAMES, PICK
from ..domain.models import Draw

THETAS = (0.5, 0.8, 0.9)
RETIRE_THETA = 0.8          # 6.4: the effect size a retired rule is shown not to have
RETIRE_AT = 20.0            # 1 / 0.05, not corrected for multiplicity (6.4)
REGISTERED_AT = 81 / 0.025  # 6.3: 53 exclusion rules + 28 condition groups share alpha/2
MIN_TRIGGERS = 100          # below this nothing is rated (6.5)
X10_WINDOWS, X10_TOP = (10, 30, 100), 6

TOO_FEW, NOT_BEYOND_CHANCE, SUPPORTED, RETIRED = (
    "資料不足", "未見超出隨機", "證據成立", "已淘汰")


@dataclass(frozen=True)
class Rule:
    code: str                  # X01 ... X10
    args: tuple[float, ...] = ()


def registered(game: str) -> tuple[Rule, ...]:
    """27 rules for 大樂透, 26 for 威力彩 (X09 needs the special number)."""
    rules = [Rule("X01", (c,)) for c in range(2, 7)]
    rules += [Rule("X02", a) for a in ((10, 3), (10, 4), (20, 5))]
    rules += [Rule("X03")] + [Rule("X04", (r,)) for r in (1, 2, 3)]
    rules += [Rule("X05", (w, h)) for w in (30, 50, 100) for h in (3, 6)]
    rules += [Rule("X06", (q,)) for q in (0.05, 0.02, 0.01)]
    rules += [Rule("X07", (w,)) for w in (5, 10, 15)]
    rules += [Rule("X09")] if game == "L" else []
    rules += [Rule("X10", (j,)) for j in (2, 3)]
    return tuple(rules)


def tail_gap(game: str, q: float) -> int:
    """X06: the shortest gap a fair game exceeds with probability at most q."""
    return math.ceil(math.log(q) / math.log(1 - PICK / GAMES[game].n))


def appearances(game: str, segment: Sequence[Draw]) -> np.ndarray:
    """[period, number - 1] -> drawn in the first zone."""
    seen = np.zeros((len(segment), GAMES[game].n), dtype=bool)
    if segment:
        rows = np.arange(len(segment))[:, None]
        seen[rows, np.array([d.main for d in segment]) - 1] = True
    return seen


def _before(table: np.ndarray, fill: int = 0) -> np.ndarray:
    """Shift by one period: what was known before each draw."""
    out = np.full_like(table, fill)
    out[1:] = table[:-1]
    return out


def _last(mask: np.ndarray) -> np.ndarray:
    """Latest row index <= t at which mask holds, else -1."""
    rows = np.where(mask, np.arange(len(mask))[:, None], -1)
    return np.maximum.accumulate(rows, axis=0)


def _count(seen: np.ndarray, window: int) -> np.ndarray:
    """Appearances in the `window` periods before t (fewer at the start)."""
    total = np.vstack([np.zeros((1, seen.shape[1]), dtype=np.int64),
                       np.cumsum(seen, axis=0, dtype=np.int64)])
    ends = np.arange(len(seen))
    return total[ends] - total[np.maximum(ends - window, 0)]


def _gap(seen: np.ndarray) -> np.ndarray:
    """Periods since last drawn, before t; 0 = in the previous one. A number not yet seen
    in the segment has the observed count, a lower bound."""
    index = np.arange(len(seen))[:, None]
    return index - 1 - _before(_last(seen), -1)


def _top(seen: np.ndarray, window: int, top: int) -> np.ndarray:
    """The `top` most drawn in the window; ties as S06: more recent first, then smaller."""
    count, gap = _count(seen, window), _gap(seen)
    number = np.broadcast_to(np.arange(seen.shape[1]), seen.shape)
    order = np.lexsort((number, gap, -count), axis=-1)  # last key is primary
    mask = np.zeros(seen.shape, dtype=bool)
    np.put_along_axis(mask, order[:, :top], True, axis=-1)
    return mask


def never_seen(game: str, segment: Sequence[Draw]) -> np.ndarray:
    """[period, number - 1] -> not drawn in any earlier period of the segment, so its gap
    is only the count observed, a lower bound (6.9)."""
    return _before(_last(appearances(game, segment)), -1) < 0


def excluded(game: str, rule: Rule, segment: Sequence[Draw],
             upcoming: bool = False) -> np.ndarray:
    """[period, number - 1] -> the rule would leave it out of that draw.

    A period the rule cannot judge yet (window not full) excludes nothing. `upcoming` adds
    a last row for the draw after the segment."""
    seen = appearances(game, segment)
    if upcoming:  # blank and never read: no row of a mask looks at its own draw
        seen = np.vstack([seen, np.zeros((1, seen.shape[1]), dtype=bool)])
    periods, n = seen.shape
    code, args, need = rule.code, rule.args, 1
    if periods == 0:
        return seen
    if code == "X01":
        need = int(args[0])
        run = np.arange(periods)[:, None] - _last(~seen)  # ending at t
        mask = _before(run) >= need
    elif code == "X02":
        need = int(args[0])
        mask = _count(seen, need) >= args[1]
    elif code == "X03":
        mask = _before(seen)
    elif code == "X04":
        previous = _before(seen)
        mask = np.zeros_like(previous)
        for step in range(1, int(args[0]) + 1):  # no wrap-around at 1 or n
            mask[:, step:] |= previous[:, :-step]
            mask[:, :-step] |= previous[:, step:]
        mask &= ~previous
    elif code == "X05":
        need = int(args[0])
        mask = _top(seen, need, int(args[1]))
    elif code == "X06":
        mask = _gap(seen) >= tail_gap(game, args[0])
    elif code == "X07":
        need = int(args[0])
        mask = _gap(seen) >= need
    elif code == "X09":
        if game != "L":
            raise ValueError("X09 applies to 大樂透 only")
        mask = np.zeros_like(seen)
        for t in range(1, periods):  # one assignment per period: the special number
            extra = segment[t - 1].extra
            if extra is not None:
                mask[t, extra - 1] = True
    elif code == "X10":
        need = max(X10_WINDOWS)
        mask = sum(_top(seen, w, X10_TOP).astype(np.int8) for w in X10_WINDOWS) >= args[0]
    else:
        raise ValueError(f"unknown rule {code}")
    mask[:min(need, periods)] = False
    return mask


def next_excluded(game: str, rule: Rule, segment: Sequence[Draw]) -> frozenset[int]:
    """What the rule leaves out of the draw after the last one of the gap-free `segment`."""
    row = excluded(game, rule, segment, upcoming=True)[-1]
    return frozenset((np.flatnonzero(row) + 1).tolist())


def outcome(mask: np.ndarray, seen: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(h, k) per period: excluded numbers that were drawn, numbers excluded."""
    return (mask & seen).sum(axis=1), mask.sum(axis=1)


def log_ratios(game: str, theta: float) -> np.ndarray:
    """log L indexed [k][h]; h > min(k, 6) cannot happen and stays 0."""
    n = GAMES[game].n
    table = np.zeros((n + 1, PICK + 1))
    for k in range(n + 1):
        z = math.fsum(comb(k, i) * comb(n - k, PICK - i) * theta ** i for i in range(PICK + 1))
        top = min(k, PICK)
        table[k, :top + 1] = (np.arange(top + 1) * math.log(theta)
                              + math.log(comb(n, PICK)) - math.log(z))
    return table


def retention_baseline(game: str, k: int) -> float:
    """Chance that a draw avoids k given numbers: C(n-k,6) / C(n,6)."""
    n = GAMES[game].n
    return comb(n - k, PICK) / comb(n, PICK)


@dataclass(frozen=True)
class Finding:
    triggers: int                 # periods in which something was excluded
    success: float | None         # 1 - sum h / sum k;   fair game: 1 - 6/n
    retention: float | None       # share of triggered periods with h = 0
    retention_base: float | None  # ... mean of C(n-k,6)/C(n,6) over the same periods
    peak_log_m: float             # largest log mean M_t so far (Ville covers any time)
    rating: str


def onward(total: float, steps: np.ndarray) -> np.ndarray:
    """Running sums that go on from `total`. cumsum adds strictly left to right, so a run
    split at any period gives bit for bit the sums of one pass."""
    return np.cumsum(np.concatenate(([total], steps)))[1:]


@lru_cache(maxsize=None)
def _tables(game: str) -> tuple[tuple[np.ndarray, ...], tuple[int, ...]]:
    """log L per theta, and C(n-k,6) per k (an exact integer)."""
    n = GAMES[game].n
    ratios = tuple(log_ratios(game, theta) for theta in THETAS)
    for table in ratios:
        table.setflags(write=False)
    return ratios, tuple(comb(n - k, PICK) for k in range(n + 1))


class Tally:
    """The sequential test of one rule, fed (h, k) block after block in period order.

    It keeps totals only: the log product per theta, two running maxima and integer
    counts (the sum of C(n-k,6) included, so the retention baseline has no rounding)."""

    COUNTS = ("triggers", "drawn", "excluded", "retained", "base")

    def __init__(self, kept: Mapping | None = None) -> None:
        kept = kept or {}
        self.logs = [float(x) for x in kept.get("logs", [0.0] * len(THETAS))]
        self.peak, self.worst = kept.get("peak", 0.0), kept.get("worst", 0.0)
        for name in self.COUNTS:
            setattr(self, name, kept.get(name, 0))

    def kept(self) -> dict:
        return {"logs": list(self.logs), "peak": self.peak, "worst": self.worst,
                **{name: getattr(self, name) for name in self.COUNTS}}

    def add(self, game: str, h: np.ndarray, k: np.ndarray) -> "Tally":
        ratios, avoid = _tables(game)
        if not len(k):
            return self
        paths = np.stack([onward(total, table[k, h]) for total, table in zip(self.logs, ratios)])
        mean = np.logaddexp.reduce(paths, axis=0) - math.log(len(THETAS))
        self.logs = [float(x) for x in paths[:, -1]]
        self.peak = max(self.peak, float(mean.max()))
        self.worst = max(self.worst, float((-paths[THETAS.index(RETIRE_THETA)]).max()))
        used = k > 0
        self.triggers += int(used.sum())
        self.drawn += int(h.sum())
        self.excluded += int(k.sum())
        self.retained += int((h[used] == 0).sum())
        self.base += sum(avoid[x] for x in k[used].tolist())
        return self

    def finding(self, game: str, threshold: float = REGISTERED_AT) -> Finding:
        success = retention = base = None
        if self.triggers:
            success = 1 - self.drawn / self.excluded
            retention = self.retained / self.triggers
            base = self.base / (self.triggers * comb(GAMES[game].n, PICK))
        if self.triggers < MIN_TRIGGERS:
            rating = TOO_FEW
        elif self.worst >= math.log(RETIRE_AT):  # 6.5: overrides support
            rating = RETIRED
        else:
            rating = SUPPORTED if self.peak >= math.log(threshold) else NOT_BEYOND_CHANCE
        return Finding(self.triggers, success, retention, base, self.peak, rating)


def assess(game: str, h: np.ndarray, k: np.ndarray, threshold: float = REGISTERED_AT) -> Finding:
    """Rate one rule from its (h, k) per period, in period order."""
    return Tally().add(game, h, k).finding(game, threshold)

"""Sequential test of the 14 soft conditions (T-83; ARCHITECTURE 6.6). Describes history
only; nothing here changes a selection or a ticket's chance of winning.

A filter S02-S14 keeps F_t, a set of combinations; under H0 the drawn one is in it with
probability pi_t = |F_t| / C(n,6). Against "the odds are phi times larger",
rho = phi pi / (1 - pi + phi pi)  and  L_t = rho/pi when y_t = 1, else (1-rho)/(1-pi);
E0[L_t | past] = pi (rho/pi) + (1-pi) (1-rho)/(1-pi) = 1. Three phi are averaged.

S01 re-weights instead: with K neighbours of the previous draw, k of them drawn,
L_t = C(n,6) W(D_t) / sum W = (1+beta)^k C(n,6) / Z(1+beta, K), the form of
`exclusion.log_ratios`, so its mean under a uniform draw is exactly 1.

y_t comes from the engine's own predicate on the drawn combination, so it means what the
condition means in the product. pi_t: in closed form where only category sizes matter
(S06, S07, S14); else by the engine's exhaustive count (once for history-free conditions,
per period for S13, which is slow).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import lru_cache
from math import comb
from typing import Callable, Mapping, Sequence

import numpy as np

from ..domain.conditions import CONDITION_IDS
from ..domain.games import GAMES, PICK
from ..domain.models import Draw, Request, parse_request
from ..engine.combos import iter_blocks, to_masks
from ..engine.context import build_context, data_gaps
from ..engine.filters import build_predicate
from . import exclusion

PHIS = (1.25, 1.5, 2.0)
RETIRE_PHI = 1.25
S01_BETA = 0.5                       # registered weighting: r=2, beta=0.5, beta_prev=0
FIXED = ("S02", "S03", "S04", "S05", "S08", "S09", "S10", "S11", "S12")


def request_for(game: str) -> Request:
    """Every condition with its registered (SPEC 1.2 default) parameters, all switched on."""
    base = parse_request({"game": game, "m": 1})
    return replace(base, conditions={cid: replace(c, enabled=True)
                                     for cid, c in base.conditions.items()})


def share_of(n: int, marked: int, allowed: tuple[int, int]) -> float:
    """Share of the C(n,6) combinations holding lo..hi of `marked` given numbers."""
    lo, hi = allowed
    return sum(comb(marked, h) * comb(n - marked, PICK - h)
               for h in range(max(lo, 0), min(hi, PICK) + 1)) / comb(n, PICK)


def share_of_two(n: int, first: int, second: int,
                 first_allowed: tuple[int, int], second_allowed: tuple[int, int]) -> float:
    """The same for two groups that do not overlap (S06: hot and cold)."""
    rest = n - first - second
    return sum(comb(first, i) * comb(second, j) * comb(rest, PICK - i - j)
               for i in range(first_allowed[0], first_allowed[1] + 1)
               for j in range(second_allowed[0], second_allowed[1] + 1)
               if i + j <= PICK) / comb(n, PICK)


def _enumerated(predicate, n: int) -> float:
    return sum(int(np.count_nonzero(predicate(chunk, masks)))
               for chunk, masks in iter_blocks(n)) / comb(n, PICK)


def fixed_shares(game: str, request: Request) -> dict[str, float]:
    """pi of the conditions that do not read history, by exhaustive count."""
    ctx = build_context(request)
    return {cid: _enumerated(build_predicate(cid, request.conditions[cid], ctx), GAMES[game].n)
            for cid in FIXED}


@dataclass(frozen=True)
class Series:
    """Per period: passed and pi of a filter. For S01: passed = k, share = K."""
    passed: np.ndarray
    share: np.ndarray


@lru_cache(maxsize=None)
def _fixed(game: str) -> dict[str, float]:
    """The shares that do not depend on a history: a full count each, so only once."""
    return fixed_shares(game, request_for(game))


def observe(game: str, segment: Sequence[Draw],
            ids: Sequence[str] = CONDITION_IDS,
            tick: Callable[[int], None] | None = None, start: int = 0) -> dict[str, Series]:
    """Each period of one verified segment, from the periods before it. A period a condition
    cannot judge yet has share = nan (S01: K = 0), so that L_t = 1. ``tick`` is told how
    many periods are done, for a caller that shows progress. Periods before ``start`` are not
    computed (their entries stay empty); the ones from it on still see the whole history."""
    request, n = request_for(game), GAMES[game].n
    periods = len(segment)
    passed = {cid: np.zeros(periods, dtype=np.int64) for cid in ids}
    share = {cid: np.full(periods, 0.0 if cid == "S01" else math.nan) for cid in ids}
    fixed = _fixed(game) if periods > start and set(ids) & set(FIXED) else {}
    history = tuple(segment)
    for t, draw in enumerate(history[start:], start):
        if tick:
            tick(t)
        now = replace(request, history=history[:t])
        gaps = data_gaps(now)
        ctx = build_context(now, {cid: replace(c, enabled=c.enabled and cid not in gaps)
                                  for cid, c in now.conditions.items()})
        row = np.array([sorted(draw.main)], dtype=np.int16)
        drawn = to_masks(row)
        for cid in ids:
            if cid in gaps:
                continue
            if cid == "S01":
                share[cid][t] = int(ctx.neighbours.sum())
                passed[cid][t] = int(ctx.neighbours[list(draw.main)].sum())
                continue
            params = now.conditions[cid].params
            predicate = build_predicate(cid, now.conditions[cid], ctx)
            passed[cid][t] = bool(predicate(row, drawn)[0])
            if cid in FIXED:
                share[cid][t] = fixed[cid]
            elif cid == "S06":
                share[cid][t] = share_of_two(n, int(ctx.hot.sum()), int(ctx.cold.sum()),
                                             params["hot_range"], params["cold_range"])
            elif cid == "S07":
                share[cid][t] = share_of(n, int(ctx.missing.sum()), params["range"])
            elif cid == "S14":
                share[cid][t] = share_of(n, int(ctx.previous.sum()), params["range"])
            else:  # S13
                share[cid][t] = _enumerated(predicate, n)
    return {cid: Series(passed[cid], share[cid]) for cid in ids}


def log_ratios(passed: np.ndarray, share: np.ndarray, phi: float) -> np.ndarray:
    """log L_t of a filter; 0 where pi is 0, 1 or unknown."""
    pi = np.asarray(share, dtype=float)
    used = (pi > 0) & (pi < 1)          # nan compares False
    safe = np.where(used, pi, 0.5)
    # rho/pi = phi/(1-pi+phi pi) ; (1-rho)/(1-pi) = 1/(1-pi+phi pi)
    out = np.where(np.asarray(passed, dtype=bool), math.log(phi), 0.0) - np.log1p((phi - 1) * safe)
    return np.where(used, out, 0.0)


class Running:
    """The sequential test of one condition, fed block after block in period order. What it
    keeps is totals only, so a long run can be stopped between blocks and go on later.
    Splitting changes no bit: log M_T = log M_s + sum of log L_t over s < t <= T, and the
    peaks are running maxima."""

    def __init__(self, cid: str, kept: Mapping | None = None) -> None:
        self.cid = cid
        kept = kept or {}
        self.totals = np.array(kept.get("totals", [0.0] * (1 if cid == "S01" else len(PHIS))))
        self.peak, self.worst = kept.get("peak", 0.0), kept.get("worst", 0.0)
        self.triggers, self.hits = kept.get("triggers", 0), kept.get("hits", 0)
        self.base = kept.get("base", 0.0)

    def kept(self) -> dict:
        return {"totals": [float(x) for x in self.totals], "peak": float(self.peak),
                "worst": float(self.worst), "triggers": int(self.triggers),
                "hits": int(self.hits), "base": float(self.base)}

    def add(self, game: str, series: Series) -> "Running":
        passed, share = series.passed, series.share
        if self.cid == "S01":
            K = share.astype(int)
            log_l = exclusion.log_ratios(game, 1 + S01_BETA)[K, passed]
            paths = exclusion.onward(self.totals[0], log_l)[None]
            mean = retire = paths[0]
            used = K > 0
        else:
            paths = np.stack([exclusion.onward(total, log_ratios(passed, share, phi))
                              for total, phi in zip(self.totals, PHIS)])
            mean = np.logaddexp.reduce(paths, axis=0) - math.log(len(PHIS))
            retire = paths[PHIS.index(RETIRE_PHI)]
            used = (share > 0) & (share < 1)
        if paths.shape[1]:
            self.totals = paths[:, -1]
        self.peak = max(self.peak, float(mean.max(initial=0.0)))
        self.worst = max(self.worst, float((-retire).max(initial=0.0)))
        self.triggers += int(used.sum())
        if self.cid != "S01":
            self.hits += int(passed[used].sum())
            self.base = float(np.cumsum(np.concatenate(([self.base], share[used])))[-1])
        return self

    def finding(self, threshold: float = exclusion.REGISTERED_AT) -> exclusion.Finding:
        """`success` is the share of informative periods passed and `retention_base` the mean
        pi over the same periods."""
        success = base = None
        if self.triggers and self.cid != "S01":
            success, base = self.hits / self.triggers, self.base / self.triggers
        if self.triggers < exclusion.MIN_TRIGGERS:
            rating = exclusion.TOO_FEW
        elif self.worst >= math.log(exclusion.RETIRE_AT):
            rating = exclusion.RETIRED
        elif self.peak >= math.log(threshold):
            rating = exclusion.SUPPORTED
        else:
            rating = exclusion.NOT_BEYOND_CHANCE
        return exclusion.Finding(self.triggers, success, success, base, self.peak, rating)


Parts = tuple[tuple[Draw, ...], ...]  # verified gap-free segments, oldest first
Kept = tuple[Parts, dict[str, dict]]  # periods counted per segment, totals of each condition


def upto(parts: Sequence[Sequence[Draw]], periods: int) -> Parts:
    """The first `periods` periods of the segments, still cut where the gaps are."""
    out = []
    for part in parts:
        if periods <= 0:
            break
        out.append(tuple(part[:periods]))
        periods -= len(part)
    return tuple(out)


def extends(seen: Parts, parts: Parts) -> bool:
    """`seen` is the beginning of `parts`: every segment unchanged but the last one, which may
    have grown since."""
    return (len(seen) <= len(parts) and seen[:-1] == parts[:max(len(seen) - 1, 0)]
            and (not seen or parts[len(seen) - 1][:len(seen[-1])] == seen[-1]))


def go_on(game: str, parts: Sequence[Sequence[Draw]], ids: Sequence[str],
          kept: Kept | None = None) -> tuple[dict[str, Running], Kept]:
    """The tests of `ids` over the whole history, its verified segments oldest first: one
    tally runs on through them, and nothing is read across a gap (row t sees only the draws
    before t of its own segment). With `kept` (from an earlier call) only the periods after
    the ones it covers are computed; it is dropped, and everything counted again, unless it
    `extends` to `parts` and has totals for every id."""
    parts = tuple(tuple(part) for part in parts)
    seen, totals = kept or ((), {})
    if not extends(seen, parts) or (seen and not set(ids) <= set(totals)):
        seen, totals = (), {}
    running = {cid: Running(cid, totals.get(cid)) for cid in ids}
    for i, part in enumerate(parts):
        if i + 1 < len(seen):
            continue
        start = len(seen[i]) if i < len(seen) else 0
        series = observe(game, part, ids, start=start)
        for cid in ids:
            running[cid].add(game, Series(series[cid].passed[start:], series[cid].share[start:]))
    return running, (parts, {cid: test.kept() for cid, test in running.items()})


def assess(game: str, cid: str, series: Sequence[Series],
           threshold: float = exclusion.REGISTERED_AT) -> exclusion.Finding:
    """Rate one condition over the segments, in period order."""
    passed = np.concatenate([s.passed for s in series]) if series else np.zeros(0, int)
    share = np.concatenate([s.share for s in series]) if series else np.zeros(0)
    return Running(cid).add(game, Series(passed, share)).finding(threshold)

"""Walk-forward back-test over one segment (SPEC 6.2) and the strategies it can run.

For every evaluated period t the strategy is handed a copy of the draws before t,
H(<t), and the identifier of t, nothing else, so it cannot read the draw it is judged
against or any later one. Settings and the base seed are fixed before the run; each
period derives its own seed from (base seed, period identifier), which does not change
when later draws are added or removed.

The caller passes ONE segment that passed G-DATA (SPEC 8.3); this module cannot check
that, and segments are never concatenated. Keep the periods used to choose settings
apart from those used to judge them (`warmup` and `stop` delimit the judged ones).
Nothing here predicts anything: draws are independent of the past, so any strategy
that only reads the past wins exactly as often as random tickets. The back-test checks
the implementation.
"""
from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from ..domain.games import GAMES, PICK
from ..domain.models import Draw, Response, Status, Ticket, history_hash
from ..domain.prizes import PrizeTable, prize_table
from ..engine import generate
from ..engine.api import EARLIER_STAGE_UNCHECKED

Strategy = Callable[[tuple[Draw, ...], str], Sequence[Ticket]]
Resolver = Callable[[str, str], "PrizeTable | None"]


def period_seed(seed: int, period: str) -> int:
    """32-bit seed of one period, fixed by the base seed and the period identifier."""
    return int.from_bytes(hashlib.sha256(f"{seed}|{period}".encode()).digest()[:4], "big")


@dataclass(frozen=True)
class PeriodResult:
    period: str
    date: str
    tickets: tuple[Ticket, ...]
    hits: tuple[int, ...]                  # first-zone numbers matched, per ticket
    extra_hits: tuple[bool, ...] | None    # None: the draw has no special / second number
    ranks: tuple[int, ...] | None          # prize tier per ticket; None: not gradable
    table: PrizeTable | None               # verified tier table of this period, if any
    time_limited: bool = False             # stopped by the wall clock: not reproducible
    refine_limited: bool = False           # refinement budget: least steps unconfirmed


@dataclass
class Backtest:
    game: str
    history_hash: str                      # of the whole segment, warm-up included
    segment: tuple[str, str]               # first and last period of the segment
    warmup: int
    periods: list[PeriodResult] = field(default_factory=list)

    @property
    def total_hits(self) -> int:
        return sum(sum(p.hits) for p in self.periods)

    @property
    def total_extra_hits(self) -> int:
        return sum(sum(p.extra_hits) for p in self.periods if p.extra_hits is not None)

    def hit_counts(self) -> list[int]:
        """Ticket-periods with 0..6 first-zone hits."""
        counts = Counter(x for p in self.periods for x in p.hits)
        return [counts[x] for x in range(PICK + 1)]

    def tier_counts(self) -> dict[tuple[str, str], int]:
        """(first period of the tier table, tier name) -> winning ticket-periods."""
        out: dict[tuple[str, str], int] = {}
        for p in self.periods:
            if p.table is None or p.ranks is None:
                continue
            for rank, tier in enumerate(p.table.tiers, 1):
                key = p.table.first_period, tier.name
                out[key] = out.get(key, 0) + p.ranks.count(rank)
        return out

    @property
    def unverified_periods(self) -> list[str]:
        """No verified tier table: hit counts only, never a neighbouring table."""
        return [p.period for p in self.periods if p.table is None]

    @property
    def missing_extra_periods(self) -> list[str]:
        return [p.period for p in self.periods if p.extra_hits is None]

    @property
    def time_limited_periods(self) -> list[str]:
        """The strategy reached its time limit: these tickets are not reproducible."""
        return [p.period for p in self.periods if p.time_limited]

    @property
    def refine_limited_periods(self) -> list[str]:
        """Looking for fewer relaxation steps ran out of its own budget (SPEC 5.2, 5.5)."""
        return [p.period for p in self.periods if p.refine_limited]


def _check_segment(game: str, segment: Sequence[Draw]) -> None:
    spec = GAMES[game]
    previous = ""
    for draw in segment:
        if not (isinstance(draw, Draw) and len(set(draw.main)) == PICK == len(draw.main)
                and all(1 <= x <= spec.n for x in draw.main)
                and (draw.extra is None or 1 <= draw.extra <= spec.extra_n)):
            raise ValueError("segment must hold parsed draws of this game")
        if draw.date <= previous:
            raise ValueError("segment must be in increasing date order")
        previous = draw.date
    if len({d.period for d in segment}) != len(segment):
        raise ValueError("segment repeats a period")


def _check_tickets(game: str, tickets: Sequence[Ticket]) -> None:
    spec = GAMES[game]
    for t in tickets:
        legal = len(set(t.main)) == PICK == len(t.main) and all(1 <= x <= spec.n for x in t.main)
        if spec.second_n:
            legal = legal and t.second is not None and 1 <= t.second <= spec.second_n
        else:
            legal = legal and t.second is None
        if not legal:
            raise ValueError(f"strategy returned an illegal ticket: {t}")
    if len({frozenset(t.main) for t in tickets}) != len(tickets):
        raise ValueError("strategy returned identical tickets")


def walk_forward(game: str, segment: Sequence[Draw], strategy: Strategy, *, warmup: int,
                 stop: int | None = None, resolve: Resolver = prize_table) -> Backtest:
    """Judge periods segment[warmup:stop], each against tickets made from earlier draws.

    `resolve` gives the tier table of a period, or None when its rules are not verified.
    """
    if game not in GAMES:
        raise ValueError('game must be "L" or "P"')
    segment = tuple(segment)
    _check_segment(game, segment)
    stop = len(segment) if stop is None else stop
    if not 0 <= warmup < stop <= len(segment):
        raise ValueError("need 0 <= warmup < stop <= len(segment)")

    result = Backtest(game, history_hash(segment), (segment[0].period, segment[-1].period), warmup)
    # only EngineStrategy keeps these logs; they grow over reuses, so look at each call's growth
    limited = getattr(strategy, "time_limited", ())
    unrefined = getattr(strategy, "refine_limited", ())
    for t in range(warmup, stop):
        draw = segment[t]
        logged, logged_refine = len(limited), len(unrefined)
        tickets = tuple(strategy(segment[:t], draw.period))
        _check_tickets(game, tickets)
        mains = np.array([t_.main for t_ in tickets], dtype=np.int64).reshape(len(tickets), PICK)
        hits = np.isin(mains, draw.main).sum(axis=1)
        table = resolve(game, draw.period)
        extra = ranks = None
        if draw.extra is not None:
            # 大樂透: the special number is among the six picked; 威力彩: second zone equal
            extra = ((mains == draw.extra).any(axis=1) if game == "L"
                     else np.array([t_.second == draw.extra for t_ in tickets], dtype=bool))
            if table is not None:
                ranks = tuple(table.ranks()[hits, extra.astype(int)].tolist())
        result.periods.append(PeriodResult(
            draw.period, draw.date, tickets, tuple(hits.tolist()),
            None if extra is None else tuple(extra.tolist()), ranks, table, len(limited) > logged,
            len(unrefined) > logged_refine))
    return result


def random_strategy(game: str, m: int, seed: int, *, h4_disjoint: bool = True,
                    h6_second_disjoint: bool = True) -> Strategy:
    """Control: m uniformly random legal tickets per period; reads no draw at all."""
    spec = GAMES[game]
    if not 1 <= m <= (spec.n // PICK if h4_disjoint else 50) \
            or (spec.second_n and h6_second_disjoint and m > spec.second_n):
        raise ValueError("m exceeds what these switches allow")

    def strategy(past: tuple[Draw, ...], period: str) -> list[Ticket]:
        rng = np.random.default_rng(period_seed(seed, period))
        if h4_disjoint:
            mains = (rng.permutation(spec.n)[:PICK * m] + 1).reshape(m, PICK)
        else:
            chosen: set[tuple[int, ...]] = set()
            while len(chosen) < m:
                chosen.add(tuple(sorted((rng.permutation(spec.n)[:PICK] + 1).tolist())))
            mains = np.array(sorted(chosen))
        if not spec.second_n:
            seconds: list[int | None] = [None] * m
        elif h6_second_disjoint:
            seconds = (rng.permutation(spec.second_n)[:m] + 1).tolist()
        else:
            seconds = rng.integers(1, spec.second_n + 1, size=m).tolist()
        return [Ticket(tuple(sorted(row)), b) for row, b in zip(mains.tolist(), seconds)]

    return strategy


class EngineStrategy:
    """The pick engine with settings fixed in advance, fed only the past draws.

    `statuses`, `time_limited` and `refine_limited` record how the runs went: a period
    stopped by the wall clock is not reproducible (SPEC 5.2); raise `time_limit_ms` and
    bound the search with `node_limit` when that must not happen. In `auto_relax` the
    search for fewer relaxation steps also has a budget of its own (SPEC 5.5: node shares,
    and a time guard for slow machines), which these settings cannot raise; periods that
    ran out of it are in `refine_limited`.

    One instance keeps the engine's history-independent filter bitmaps between periods
    (at most about 55 MB, released with the instance). It only saves time, which can let
    a period finish that would otherwise have reached a time limit.
    """

    def __init__(self, settings: Mapping[str, Any]) -> None:
        if {"history", "previous_draw", "previous_from"} & set(settings):
            raise ValueError("history and previous_draw come from the walk itself")
        if type(settings.get("seed")) is not int:
            raise ValueError("a back-test needs a fixed integer seed")
        self.settings = dict(settings)
        self._bitmaps: dict = {}           # filled by the engine, opaque here
        self.statuses: Counter[str] = Counter()
        self.time_limited: list[str] = []
        self.refine_limited: list[str] = []
        self.last: Response | None = None  # full response of the latest call

    def __call__(self, past: tuple[Draw, ...], period: str) -> list[Ticket]:
        response = generate({
            **self.settings, "seed": period_seed(self.settings["seed"], period),
            "history": [{"period": d.period, "date": d.date, "main": list(d.main),
                         "extra": d.extra} for d in past]},
            shared_bitmaps=self._bitmaps)
        self.last = response
        if response.status is Status.INVALID_REQUEST:
            raise ValueError(f"engine rejected the settings: {response.diagnostics.messages}")
        self.statuses[response.status.value] += 1
        if response.diagnostics.limit_hit == "time_limit_ms":
            self.time_limited.append(period)
        # the engine marks every unconfirmed stage; with no request limit hit, only its
        # refinement budget can be the reason (a node_limit stop is reproducible)
        elif (response.diagnostics.limit_hit is None
              and EARLIER_STAGE_UNCHECKED in response.diagnostics.messages):
            self.refine_limited.append(period)
        return response.tickets

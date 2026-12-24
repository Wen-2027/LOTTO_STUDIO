"""Prize tiers by draw period (SPEC 4.2, D-025). Pure functions, no I/O.

A table applies only to the periods whose official announcement was read. Every other
period is NOT_VERIFIED: report the hit counts only and never borrow a neighbouring
table. Tiers are about matching; prize money changes between periods and is not modelled.

The `extra_hit` flag means what it means on the ticket: 大樂透, the special number is
among the six picked; 威力彩, the second-zone number is equal.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from .games import PICK

VERIFIED = "VERIFIED"
NOT_VERIFIED = "NOT_VERIFIED"
UNVERIFIED_RANK = -1   # graded value when no verified table covers the period
NO_PRIZE = 0
VERIFIED_ON = "2026-12-24"

_SITE = "https://lotto.ctbcbank.com/"
_END_OF_FOURTH_TERM = _SITE + "news1121016.htm"  # names the last period of each game


@dataclass(frozen=True)
class Tier:
    name: str
    hits: int                # first-zone numbers matched
    extra: bool | None       # special / second number: must hit, must miss, not looked at


@dataclass(frozen=True)
class PrizeTable:
    game: str
    first_period: str        # inclusive
    last_period: str         # inclusive
    tiers: tuple[Tier, ...]  # tiers[0] is rank 1
    sources: tuple[str, ...]
    verified_on: str = VERIFIED_ON

    def ranks(self) -> np.ndarray:
        """Lookup [hits, extra_hit] -> rank (NO_PRIZE when nothing is won)."""
        table = np.full((PICK + 1, 2), NO_PRIZE, dtype=np.int8)
        for rank, tier in reversed(list(enumerate(self.tiers, 1))):
            table[tier.hits, slice(None) if tier.extra is None else int(tier.extra)] = rank
        return table


def _tiers(*rows: tuple[str, int, bool | None]) -> tuple[Tier, ...]:
    return tuple(Tier(*row) for row in rows)


_L_TOP = (("頭獎", 6, None), ("貳獎", 5, True), ("參獎", 5, False), ("肆獎", 4, True),
          ("伍獎", 4, False), ("陸獎", 3, True))
_P_TOP = (("頭獎", 6, True), ("貳獎", 6, False), ("參獎", 5, True), ("肆獎", 5, False),
          ("伍獎", 4, True), ("陸獎", 4, False), ("柒獎", 3, True), ("捌獎", 2, True))

# The first sequence number 000001 follows the period numbering; the announcements
# give the start date of each game, not the number of its first period.
TABLES: tuple[PrizeTable, ...] = (
    PrizeTable("L", "096000001", "103000080",
               _tiers(*_L_TOP, ("普獎", 3, False)),
               (_SITE + "news951228.htm", _SITE + "news1021227-2.htm")),
    PrizeTable("L", "103000081", "112000116",
               _tiers(*_L_TOP, ("柒獎", 2, True), ("普獎", 3, False)),
               (_SITE + "news1030722.htm", _SITE + "news1060706.htm", _END_OF_FOURTH_TERM)),
    PrizeTable("P", "097000001", "099000071",
               _tiers(*_P_TOP, ("普獎", 1, True)),
               (_SITE + "news970116_1.htm",)),
    PrizeTable("P", "099000072", "112000104",
               _tiers(*_P_TOP, ("玖獎", 3, False), ("普獎", 1, True)),
               (_SITE + "news990902_4.html", _SITE + "news1021227-2.htm", _END_OF_FOURTH_TERM)),
)

_PERIOD = re.compile(r"[0-9]{3}(?!000000)[0-9]{6}")  # ROC year + sequence in that year


def _number(period: str) -> int:
    return int(period) if _PERIOD.fullmatch(period) else -1


def prize_table(game: str, period: str) -> PrizeTable | None:
    """The verified table for this draw, or None: not verified."""
    number = _number(str(period))
    for table in TABLES:
        if table.game == game and int(table.first_period) <= number <= int(table.last_period):
            return table
    return None


def period_status(game: str, period: str) -> str:
    return NOT_VERIFIED if prize_table(game, period) is None else VERIFIED


def grade(game: str, periods, hits, extra_hit) -> np.ndarray:
    """Rank of every ticket-draw pair; the three inputs broadcast against each other.

    Returns int8: 1.. rank in that period's table, NO_PRIZE, or UNVERIFIED_RANK when no
    verified table covers the period (including a period that is not 9 digits).
    """
    if game not in {t.game for t in TABLES}:
        raise ValueError(f"unknown game {game!r}")
    hits, extra_hit = np.asarray(hits), np.asarray(extra_hit)
    if hits.size and (hits.dtype.kind not in "iu" or hits.min() < 0 or hits.max() > PICK):
        raise ValueError(f"hits must be integers in 0..{PICK}")
    if extra_hit.size and extra_hit.dtype != bool:
        raise ValueError("extra_hit must be boolean")
    text = np.asarray(periods, dtype=str)
    unique, inverse = np.unique(text, return_inverse=True)  # parse each period once
    numbers = np.array([_number(p) for p in unique.tolist()], dtype=np.int64)[inverse].reshape(text.shape)
    numbers, hits, extra_hit = np.broadcast_arrays(numbers, hits.astype(np.int8), extra_hit.astype(np.int8))
    out = np.full(numbers.shape, UNVERIFIED_RANK, dtype=np.int8)
    for table in TABLES:
        if table.game == game:
            inside = (numbers >= int(table.first_period)) & (numbers <= int(table.last_period))
            out[inside] = table.ranks()[hits[inside], extra_hit[inside]]
    return out


def tier_name(game: str, period: str, rank: int) -> str | None:
    """Name of a rank returned by `grade`; None for no prize or an unverified period."""
    table = prize_table(game, period)
    if table is None or not 1 <= rank <= len(table.tiers):
        return None
    return table.tiers[rank - 1].name

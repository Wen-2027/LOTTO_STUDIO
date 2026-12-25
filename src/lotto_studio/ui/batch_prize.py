"""Compare the user's tickets with every period of a span of history (T-54).

No Streamlit, no data access: the caller hands over the records and the parsed draws.
Tiers come from the domain's table of each period; a period without a verified table,
or without its special / second number, is never given one.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator, Sequence

import numpy as np

from ..domain.games import GAMES, PICK
from ..domain.models import Draw
from ..domain.prizes import NO_PRIZE, UNVERIFIED_RANK, grade, prize_table, tier_name
from .prize import NOT_WON, TIER_UNVERIFIED
from .records import Record

EXTRA_MISSING = "開獎資料缺此號，未判斷"


@dataclass(frozen=True)
class Batch:
    """Every ticket against every period; the matrices are [ticket, period]."""
    game: str
    draws: tuple[Draw, ...]  # oldest first
    hits: np.ndarray         # first-zone numbers matched
    bonus: np.ndarray        # special / second number hit; False where unknown
    known: np.ndarray        # per period: the special / second number is in the data
    ranks: np.ndarray        # tier rank, NO_PRIZE or UNVERIFIED_RANK (no table or no extra)

    def hit_counts(self) -> list[tuple[int, int, int]]:
        """Per first-zone hit count 0..6: ticket-periods with the extra hit, missed, unknown."""
        size = PICK + 1
        yes = np.bincount(self.hits[self.bonus], minlength=size)
        no = np.bincount(self.hits[:, self.known][~self.bonus[:, self.known]], minlength=size)
        unknown = np.bincount(self.hits[:, ~self.known].ravel(), minlength=size)
        return [(int(a), int(b), int(c)) for a, b, c in zip(yes, no, unknown)]

    def period_counts(self) -> tuple[int, int, int]:
        """Periods judged by a verified table, without one, and lacking the extra number."""
        verified = np.array([prize_table(self.game, d.period) is not None for d in self.draws])
        return (int((verified & self.known).sum()), int((~verified & self.known).sum()),
                int((~self.known).sum()))

    def tier_counts(self) -> list[tuple[str, str, int]]:
        """(first period of the rule table, tier, ticket-periods); judged periods only."""
        columns: dict[str, list[int]] = {}
        names: dict[str, tuple[str, ...]] = {}
        for index, draw in enumerate(self.draws):
            table = prize_table(self.game, draw.period)
            if table is not None and self.known[index]:
                columns.setdefault(table.first_period, []).append(index)
                names[table.first_period] = tuple(t.name for t in table.tiers)
        rows = []
        for first, chosen in columns.items():
            counts = np.bincount(self.ranks[:, chosen].ravel(), minlength=len(names[first]) + 1)
            rows.extend((first, name, int(counts[rank]))
                        for rank, name in enumerate(names[first], 1))
        return rows

    def matches(self, minimum: int) -> np.ndarray:
        """Ticket-periods with at least `minimum` first-zone hits or a named tier.

        Returned as positions for `rows`: newest period first, then ticket order.
        """
        chosen = (self.hits >= minimum) | (self.ranks > NO_PRIZE)
        return np.flatnonzero(chosen[:, ::-1].T)

    def rows(self, positions: Sequence[int]) -> Iterator[tuple[Draw, int, int, str, str]]:
        """(draw, ticket index, first-zone hits, extra hit, tier) per position."""
        tickets = self.hits.shape[0]
        for position in positions:
            back, ticket = divmod(int(position), tickets)
            index = len(self.draws) - 1 - back
            draw = self.draws[index]
            extra = EXTRA_MISSING if not self.known[index] else \
                "是" if self.bonus[ticket, index] else "否"
            rank = int(self.ranks[ticket, index])
            if not self.known[index]:
                tier = EXTRA_MISSING
            elif rank == UNVERIFIED_RANK:
                tier = TIER_UNVERIFIED
            else:
                tier = NOT_WON if rank == NO_PRIZE else tier_name(self.game, draw.period, rank)
            yield draw, ticket, int(self.hits[ticket, index]), extra, tier


def _one_hot(rows: Sequence[Sequence[int]], n: int) -> np.ndarray:
    out = np.zeros((len(rows), n + 1), dtype=np.uint8)  # column 0 stays empty
    out[np.arange(len(rows))[:, None], np.array(rows)] = 1
    return out


def compare(game: str, records: Sequence[Record], draws: Sequence[Draw]) -> Batch:
    """`records` are of `game`; both sequences must be non-empty."""
    if not records or not draws:
        raise ValueError("records and draws must be non-empty")
    spec = GAMES[game]
    tickets = _one_hot([r["main"] for r in records], spec.n)
    hits = (tickets @ _one_hot([d.main for d in draws], spec.n).T).astype(np.int8)
    known = np.array([d.extra is not None for d in draws])
    extras = np.array([0 if d.extra is None else d.extra for d in draws])
    if game == "L":  # the special number is among the ticket's six
        bonus = tickets[:, extras].astype(bool)
    else:
        bonus = np.array([r["second"] for r in records])[:, None] == extras[None, :]
    bonus &= known
    ranks = grade(game, [d.period for d in draws], hits, bonus)
    ranks[:, ~known] = UNVERIFIED_RANK
    return Batch(game, tuple(draws), hits, bonus, known, ranks)

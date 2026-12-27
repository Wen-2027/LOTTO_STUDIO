"""Tickets the user marked as bought, set against the loaded draws (T-86). No Streamlit, no I/O.

No amount of money is read, computed or shown: the hosting terms do not allow financial
information, so a ticket carries only its numbers, its period and the bought mark.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

from ..domain.models import Draw
from .prize import match, tier_labels
from .records import Record

NO_EXTRA = "缺特別號／第二區資料，無法判定獎級"
BAD_DRAW = "開獎資料異常，未核對"


@dataclass(frozen=True)
class Known:
    draw: Draw
    pending: bool = False  # only the daily page has it: not yet checked against a yearly file


@dataclass(frozen=True)
class Checked:
    index: int              # 1-based position among all records
    record: Record
    known: Known | None     # None: the loaded data has no such period
    hits: int | None = None
    bonus: bool | None = None
    tier: str = ""


def known_draws(draws: Iterable[Draw], latest: Mapping, daily: Iterable[Mapping],
                mismatch: Sequence[str] = ()) -> dict[str, Known]:
    """By period: the verified segment, the newest clean row, and every daily-only row."""
    known = {d.period: Known(d) for d in draws}
    for facts, pending in ((latest, False), *((row, True) for row in daily)):
        if not facts or facts["period"] in mismatch:
            continue
        period = facts["period"]
        if period not in known:
            draw = Draw(period, facts["date"], tuple(sorted(facts["main"])), facts["extra"])
            known[period] = Known(draw, pending)
        elif pending:
            known[period] = Known(known[period].draw, True)
    return known


def check(game: str, records: Sequence[Record], known: Mapping[str, Known]) -> list[Checked]:
    """One entry per bought ticket of `game`, in record order."""
    out = []
    for index, record in enumerate(records, 1):
        if record["game"] != game or not record.get("bought"):
            continue
        found = known.get(record["draw_period"])
        if found is None:
            out.append(Checked(index, record, None))
            continue
        draw = found.draw
        if draw.extra is None:
            hits = len(set(record["main"]) & set(draw.main))
            out.append(Checked(index, record, found, hits, None, NO_EXTRA))
            continue
        try:
            hits, bonus = match(game, [record], draw.main, draw.extra)
        except ValueError:
            out.append(Checked(index, record, found, tier=BAD_DRAW))
            continue
        tier = tier_labels(game, draw.period, hits, bonus)[0]
        out.append(Checked(index, record, found, hits[0], bonus[0], tier))
    return out

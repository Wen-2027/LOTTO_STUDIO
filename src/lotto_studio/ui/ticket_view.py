"""Read-only figures under a result: each ticket's last digits and omissions (SPEC 10, T-184).

Descriptive only. The omissions come from the loaded draws; without them none is shown.
"""
from __future__ import annotations

from itertools import combinations
from typing import Sequence

import streamlit as st

from ..backtest import features
from ..domain.games import GAMES, PICK
from ..domain.models import Draw, Ticket
from . import local_data
from .indicator_view import Rows, band_names
from .texts import LOADING, NO_DATA, NOT_ENABLED, segment_name

# T-234: pairs grow with the square of the tickets (50 tickets: 1,225 rows). Up to 28 rows,
# the 8 tickets of the largest result with H4 on, the table shows and prints whole
PAIR_ROWS_SHOWN = 28
PAIR_TABLE_HEIGHT = 360  # px; a longer table scrolls inside this


def tail_rows(game: str, tickets: Sequence[Ticket]) -> Rows:
    rows = []
    for index, ticket in enumerate(tickets, 1):
        counts = features.tail_counts(game, ticket.main)
        rows.append({"注": f"第 {index} 注",
                     "尾數×個數": "、".join(f"{d}×{c}" for d, c in enumerate(counts) if c),
                     "不同尾數": str(sum(c > 0 for c in counts)), "同尾最多": str(max(counts))})
    return rows


def _tail_lines(rows: Rows) -> str:
    """T-245: one line per ticket wraps with the page; four columns scrolled sideways on a
    phone. Only for cells of our own figures: nothing is escaped."""
    return "\n".join(f"- {row['注']}：{row['尾數×個數']}（不同尾數 {row['不同尾數']}、"
                     f"同尾最多 {row['同尾最多']}）" for row in rows)


def shared_rows(game: str, tickets: Sequence[Ticket]) -> Rows:
    """One row per pair of tickets."""
    rows = []
    for (i, a), (j, b) in combinations(enumerate(tickets, 1), 2):
        both = [str(d) for d, (x, y) in enumerate(zip(features.tail_counts(game, a.main),
                                                      features.tail_counts(game, b.main)))
                if x and y]
        rows.append({"注組": f"第 {i}＋{j} 注",
                     "共同尾數種類": str(features.shared_tails(game, a.main, b.main)),
                     "共同尾數": "、".join(both) or "—"})
    return rows


def gap_rows(game: str, draws: Sequence[Draw], tickets: Sequence[Ticket]) -> Rows:
    """[] without draws: no figure stands in for missing data."""
    rows: Rows = []
    for index, ticket in enumerate(tickets, 1):
        found = features.ticket_gaps(game, draws, ticket.main)
        if found is None:
            return []
        rows.append({"注": f"第 {index} 注",
                     "遺漏總和": f"{'≥' if found.lower_bound else ''}{found.total}",
                     "各區間顆數": "／".join(map(str, found.bands))})
    return rows


def _omissions(game: str, tickets: Sequence[Ticket]) -> None:
    data = local_data.current(game)
    if data is not None and data.problem and not local_data.loading():
        st.warning(data.problem)
    rows = gap_rows(game, () if data is None else data.draws, tickets)
    if data is None or not rows:
        why = LOADING if local_data.loading() else f"{NOT_ENABLED}（{NO_DATA}）"
        st.info(f"{why}。不顯示遺漏。")
        return
    from .main_stats_view import data_warnings  # on first use: not paid for without data
    st.dataframe(rows, hide_index=True, height="content")
    st.caption(f"以目前載入的最新{segment_name(data.corroborated_boundaries)}計算：{len(data.draws):,} 期，"
               f"截至期別 {data.last_period}（{data.last_date}）。遺漏總和是六個號碼目前遺漏期數相加"
               f"（最新一期開出為 0）；公平遊戲的理論長期平均為 {GAMES[game].n - PICK}。"
               f"各區間顆數依序為遺漏 {'、'.join(band_names())} 期。「≥」表示有號碼在本段資料內未曾開出，"
               "總和只是下限。遺漏大不代表快開了。")
    data_warnings(data, game, data.last_date)


def render(game: str, tickets: Sequence[Ticket]) -> None:
    with st.expander("逐注尾數與遺漏（只供描述）"):
        st.caption("只描述這些號碼與過去開獎，不會改變任何一注的中獎機率，也不代表哪一注比較可能中獎。")
        st.markdown("**各注尾數組成**")
        st.markdown(_tail_lines(tail_rows(game, tickets)))
        st.caption("尾數是號碼的個位數，只看第一區；「1×2」指尾數 1 的號碼有 2 個。")
        if len(tickets) > 1:
            st.markdown("**注與注之間的共同尾數**")
            pairs = shared_rows(game, tickets)
            long = len(pairs) > PAIR_ROWS_SHOWN
            st.dataframe(pairs, hide_index=True,
                         height=PAIR_TABLE_HEIGHT if long else "content")
            if long:  # the grid draws the rows in view only, on paper too
                st.caption(f"共 {len(pairs):,} 組，在表內捲動查看；列印只含表中當時看得到的列。")
        st.markdown("**各注號碼目前的遺漏**")
        _omissions(game, tickets)

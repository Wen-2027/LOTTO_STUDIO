"""S07 and S09 figures of the chosen part of the history (T-83). Descriptive only.

Off until asked for: not yet seen with real data on screen, so it costs the page
nothing and cannot break it unasked.
"""
from __future__ import annotations

from math import comb
from typing import Mapping, Sequence

import streamlit as st

from ..backtest import features
from ..backtest.exclusion import appearances
from ..domain.games import GAMES, PICK
from ..domain.models import Draw
from .texts import NO_DATA, NOT_ENABLED
from .widgets import init

Rows = list[dict[str, str]]


def _number(value: float | None, digits: int = 1) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def band_names() -> list[str]:
    edges = features.GAP_BANDS
    return [f"{a}～{b - 1}" for a, b in zip(edges, edges[1:])] + [f"{edges[-1]} 以上"]


def gap_rows(summary: Mapping[int, features.Gap]) -> Rows:
    """A number not seen in the period has only lower bounds, marked as such."""
    return [{"號碼": f"{x:02d}",
             "截至末期遺漏": f"≥{g.current}" if g.never_seen else str(g.current),
             "平均": _number(g.mean), "中位數": _number(g.median),
             "最長": "—" if g.longest is None else str(g.longest),
             "理論百分位": f"{'≥' if g.never_seen else ''}{g.percentile:.1%}",
             "倍率": f"{'≥' if g.never_seen else ''}{g.multiple:.2f}"}
            for x, g in summary.items()]


def tail_tables(game: str, ages: Sequence[tuple[int, bool]],
                tally: tuple[Sequence[int], Sequence[int], Sequence[int]],
                periods: int) -> tuple[Rows, Rows, Rows]:
    """(per digit, by number of different tails, by size of the fullest tail); each share
    of the history stands beside the exact chance. `periods` must be positive."""
    n, law = GAMES[game].n, features.tail_law(game)
    held, kinds, most = tally
    digits = [{"尾數": str(d), "號碼個數": str(size),
               "截至末期遺漏期數": f"≥{ages[d][0]}" if ages[d][1] else str(ages[d][0]),
               "理論每期出現機率": f"{chance:.2%}", "實際比例": f"{held[d] / periods:.2%}"}
              for d, (size, chance) in enumerate(zip(features.tail_sizes(game),
                                                     features.tail_chances(game)))]
    spread = [[{label: str(k), "理論機率": f"{theory[k] / comb(n, PICK):.2%}",
                "實際比例": f"{seen[k] / periods:.2%}"}
               for k in range(PICK + 1) if theory[k]]
              for label, theory, seen in (("不同尾數種類", law.sum(axis=1), kinds),
                                          ("同尾最多幾個", law.sum(axis=0), most))]
    return digits, spread[0], spread[1]


def _gaps(game: str, draws: Sequence[Draw]) -> None:
    st.markdown("**S07 遺漏期數**")
    st.table(gap_rows(features.gap_summary(game, draws)), hide_index=True, height=360)
    st.caption(f"公平遊戲的理論平均遺漏為 {features.mean_gap(game):.2f} 期。理論百分位是遺漏不超過"
               f"該值的機率，倍率是該值除以理論平均；「末期」為 {draws[-1].date}，"
               "兩者都不代表「快開了」。")
    pooled = features.window_mean_gap(game, len(draws))
    each = features.number_mean_gap(game, len(draws))
    if pooled is not None and each is not None:
        st.caption(f"「平均」「中位數」「最長」只算首尾都在期間內的遺漏，期間越短越偏低。"
                   f"{len(draws):,} 期時有兩個算法不同的理論期望：表格逐號「平均」的單號期望"
                   f"（該號有完成的遺漏時）約 {each:.2f} 期；所有號碼完成的遺漏合併計算的合併值"
                   f"（期望總長度÷期望個數）約 {pooled:.2f} 期。下方區間分布與總和在短期間同樣偏向"
                   "短遺漏。")
    totals = features.gap_totals(game, draws)
    if totals.bands is None or totals.mean_sum is None:
        st.info("資料不足：所選期間內，尚未每個號碼都開出過，無法計算區間分布。")
        return
    st.table([{"開出前遺漏（期）": name, "理論比例": f"{theory:.2%}", "實際比例": f"{seen:.2%}"}
              for name, theory, seen in zip(band_names(), features.band_chances(game),
                                            totals.bands)], hide_index=True)
    st.caption(f"每期六個號碼開出前的遺漏總和：實際平均 {totals.mean_sum:.1f}，理論長期平均 "
               f"{GAMES[game].n - PICK}（{totals.periods:,} 期）。")


def _tails(game: str, draws: Sequence[Draw]) -> None:
    st.markdown("**S09 尾數**")
    digits, kinds, most = tail_tables(game, features.tail_gaps(game, draws),
                                      features.tail_tally(appearances(game, draws)), len(draws))
    st.table(digits, hide_index=True)
    left, right = st.columns(2, gap="medium")
    with left:
        st.table(kinds, hide_index=True)
    with right:
        st.table(most, hide_index=True)


def render(game: str, draws: Sequence[Draw]) -> None:
    if not st.toggle("顯示 S07／S09 指標（遺漏分布與尾數）", key=init("w_stats_indicators", False)):
        return
    if not draws:
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。")
        return
    st.caption("以上方選定的期間計算；只描述過去，不代表任何號碼之後比較可能開出。")
    _gaps(game, draws)
    _tails(game, draws)

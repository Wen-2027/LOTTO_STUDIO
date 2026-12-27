"""T-83: history figures of the exclusion rules (ARCHITECTURE 6). Off by default.

Descriptive only: nothing here changes a selection or switches a rule on. The page is
offered only when LOTTO_RESEARCH=1 (SPEC 10: enabled after the basic features are).
It reads the latest verified segment, the same history the back-test uses.
"""
from __future__ import annotations

import os
from typing import Any, Sequence

import streamlit as st

from ..backtest import exclusion, metrics
from ..domain.games import GAMES, PICK
from ..domain.models import Draw
from . import local_data
from .attribution import attribution_line
from .main_stats_view import data_problem
from .texts import GAME_NAMES, NO_DATA, NOT_ENABLED, segment_name
from .widgets import corroborated_warning, init

PAGE = "策略研究"
FLAG = "LOTTO_RESEARCH"


def enabled() -> bool:
    return os.environ.get(FLAG, "").strip() == "1"


def describe(rule: exclusion.Rule) -> str:
    a = tuple(f"{x:g}" for x in rule.args)
    words = {
        "X01": "連續開出 {0} 期以上", "X02": "近 {0} 期開出 {1} 次以上", "X03": "上期開出號",
        "X04": "上期鄰號（距離 {0} 內）", "X05": "近 {0} 期最常開出的 {1} 個",
        "X06": "遺漏超過尾端機率 {0}", "X07": "遺漏 {0} 期以上", "X09": "上期特別號",
        "X10": "三種期間熱號中至少 {0} 種入榜",
    }
    return f"{rule.code}　" + words[rule.code].format(*a)


def _percent(value: float | None) -> str:
    return "—" if value is None else f"{value:.2%}"


def rows(game: str, draws: Sequence[Draw]) -> list[dict[str, Any]]:
    """One row per registered rule over a gap-free history."""
    seen = exclusion.appearances(game, draws)
    out = []
    for rule in exclusion.registered(game):
        h, k = exclusion.outcome(exclusion.excluded(game, rule, draws), seen)
        found = exclusion.assess(game, h, k)
        figures = metrics.measure(game, h, k)
        out.append({
            "排除規則": describe(rule), "觸發期數": found.triggers, "評級": found.rating,
            "誤排率": _percent(figures.mistaken), "完整保留": _percent(found.retention),
            "保留基準": _percent(found.retention_base), "中 3 以上": _percent(figures.hit),
        })
    return out


def render() -> None:
    st.header(PAGE)
    st.caption("只描述歷史：不影響選號、不啟用任何排除，也不改變任何一注的中獎機率。")
    if not local_data.configured():
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。")
        return
    game = st.radio("彩種", list(GAMES), format_func=GAME_NAMES.__getitem__, horizontal=True,
                    key=init("w_research_game", next(iter(GAMES))))
    data = local_data.current(game)
    if data is None or data.problem:
        if data is not None:
            data_problem(data)
        return
    if not data.draws:
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。")
        return
    st.caption(f"最新{segment_name(data.corroborated_boundaries)} {len(data.draws):,} 期"
               f"（期別 {data.first_period}～{data.last_period}），資料截止 {data.last_date}。")
    corroborated_warning("本段歷史", data.corroborated_boundaries)
    for note in data.notes:
        st.caption(note)
    if not st.button("計算排除規則研究", type="primary", size="large", width="stretch"):
        return
    with st.spinner("計算中"):
        table = rows(game, data.draws)
    st.dataframe(table, hide_index=True)
    st.caption(f"公平開獎基準：誤排率 {_percent(PICK / GAMES[game].n)}、"
               f"中 3 以上 {_percent(metrics.hit_baseline(game))}。"
               "「證據成立」門檻已扣除同時檢定多條規則；評級只說明歷史，不保證未來。")
    attribution_line(game)

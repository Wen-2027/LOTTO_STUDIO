"""Distribution of the first-zone numbers of the loaded segment (SPEC 6.1, T-46).

All figures come from stats.main_statistics over the latest verified continuous
segment that local_data hands over; without it nothing numeric is shown.
"""
from __future__ import annotations

from typing import Sequence

import streamlit as st

from ..domain.games import GAMES, PICK
from ..stats import MainStats, main_statistics
from ..stats.main import ZONE_STARTS
from . import local_data
from .attribution import attribution_line
from .texts import GAME_NAMES, NO_DATA, NOT_ENABLED
from .widgets import corroborated_warning, init

TOP_PAIRS = 10


def data_problem(data: local_data.LocalData | local_data.Health) -> None:
    """Why the configured data gives no figures."""
    st.warning(f"{local_data.label()}未載入：{data.problem}")
    st.info(f"{NOT_ENABLED}（{NO_DATA}）。")


def _counts(title: str, label: str, names: Sequence[object], values: Sequence[int],
            column: str = "期數") -> None:
    st.markdown(f"**{title}**")
    st.table([{label: str(name), column: value} for name, value in zip(names, values)],
             hide_index=True)


def _frequency(stats: MainStats, n: int) -> None:
    st.markdown("**號碼出現次數**")
    st.bar_chart({"號碼": [f"{x:02d}" for x in stats.frequency],
                  "次數": list(stats.frequency.values())}, x="號碼", y="次數")
    st.caption(f"均勻隨機下，每個號碼的期望次數為 {stats.periods * PICK / n:.1f}。"
               "遺漏是距最近一次出現的期數（0＝最新一期有開出）。")
    st.table([{
        "號碼": f"{x:02d}",
        "次數": count,
        "占期數": f"{count / stats.periods:.2%}",
        "遺漏": "未出現" if stats.gaps[x] is None else str(stats.gaps[x]),
    } for x, count in stats.frequency.items()], hide_index=True, height=360)


def _shape(stats: MainStats, n: int) -> None:
    _counts("奇偶（一期裡的奇數個數）", "奇數個數", range(PICK + 1), stats.odd_counts)
    st.markdown("**和值**")
    st.bar_chart({"和值": list(stats.sums), "期數": list(stats.sums.values())},
                 x="和值", y="期數")
    st.caption(f"平均和值 {stats.sum_mean:.1f}。")
    _counts("連號（一期裡最長的連續號碼個數）", "最長連號", range(1, PICK + 1),
            stats.longest_runs)
    starts = [z for z in ZONE_STARTS if z <= n]
    ends = [*(z - 1 for z in starts[1:]), n]
    _counts("區段：各區段開出的號碼總數", "區段",
            [f"{a:02d}～{b:02d}" for a, b in zip(starts, ends)], stats.zone_numbers, "號碼數")
    _counts("區段：一期分散到幾段", "段數", range(1, len(ZONE_STARTS) + 1), stats.zones_used)
    _counts("區段：一期裡單一區段最多幾個", "個數", range(1, PICK + 1), stats.zone_peaks)


def _pairs(stats: MainStats, n: int) -> None:
    pairs = sorted(((stats.cooccurrence[i][j], i + 1, j + 1)
                    for i in range(n) for j in range(i + 1, n)),
                   key=lambda p: (-p[0], p[1], p[2]))[:TOP_PAIRS]
    st.markdown(f"**共現：同一期開出次數最多的 {TOP_PAIRS} 對**")
    st.table([{"配對": f"{i:02d}、{j:02d}", "次數": count} for count, i, j in pairs],
             hide_index=True)
    expected = stats.periods * PICK * (PICK - 1) / (n * (n - 1))
    st.caption(f"均勻隨機下，每一對的期望次數為 {expected:.1f}。配對很多，"
               "其中一些明顯高於期望屬於正常的隨機起伏。")


def _uniformity(stats: MainStats) -> None:
    test = stats.uniformity
    assert test is not None
    st.markdown("**號碼頻率均勻性檢定（已修正不放回抽樣）**")
    st.markdown(f"Q* = {test.q_star:.2f}，自由度 {test.df}，p 值 {test.p_value:.4f}。")
    if test.low_expected:
        st.caption(f"每號期望次數只有 {test.expected:.1f}，樣本偏少，p 值僅供參考。")
    st.caption("p 值只描述歷史次數與均勻分布的差距，不代表任何號碼之後比較可能開出。")


def _show(data: local_data.LocalData, game: str) -> None:
    stats = main_statistics(data.draws, game)
    if stats.error is not None:  # not reachable with a parsed, non-empty segment
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。")
        return
    st.info(f"樣本 {stats.periods:,} 期（期別 {stats.first_period}～{stats.last_period}，"
            f"開獎日期 {stats.first_date}～{stats.last_date}）；資料截止 {stats.last_date}。")
    if data.corroborated_boundaries:
        st.caption("只計最新的連續區段，不跨缺期或未接合的邊界合併。")
        corroborated_warning("本段歷史", data.corroborated_boundaries)
    else:
        st.caption("只計最新已驗證的連續區段，不跨缺期或未確認的邊界合併。")
    if data.newer_unverified:
        st.warning("資料檔另有較新但未通過驗證的期別，未納入。")
    if data.stale:
        st.warning("資料最新一期距今超過 7 天。")
    for note in data.notes:
        st.caption(note)
    n = GAMES[game].n
    _frequency(stats, n)
    _shape(stats, n)
    _pairs(stats, n)
    _uniformity(stats)
    attribution_line(game)


def render() -> None:
    """Call only when a data directory is configured."""
    st.subheader("主號分布（第一區）")
    st.caption("歷史描述，不是預測，也不影響選號或中獎機率；不含特別號與第二區。")
    game = st.radio("彩種", list(GAMES), format_func=GAME_NAMES.__getitem__,
                    horizontal=True, key=init("w_stats_game", "L"))
    data = local_data.current(game)
    if data is None:
        return
    if data.problem:
        data_problem(data)
        return
    _show(data, game)

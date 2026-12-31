"""Distribution of the first-zone numbers of the loaded segment (SPEC 6.1, T-46).

All figures come from stats.main_statistics over the latest verified continuous
segment that local_data hands over; without it nothing numeric is shown.
"""
from __future__ import annotations

from typing import Sequence

import streamlit as st

from ..domain.games import GAMES, PICK
from ..domain.models import Draw
from ..stats import MainStats, main_statistics
from ..stats.main import ZONE_STARTS
from . import charts, indicator_view, local_data
from .texts import (CUSTOM_WINDOW, GAME_NAMES, LOADING_NOTICE, NO_DATA, NOT_ENABLED,
                    WINDOW_CHOICES, window_name)
from .widgets import corroborated_warning, init, period_span

TOP = 10
SUM_STEP = 10
CUSTOM_PRESET = 50  # periods first offered for a custom range
SHARE_NOTE = "排行只描述過去，不代表之後較可能或較不可能開出。"


def data_problem(data: local_data.LocalData | local_data.Health) -> None:
    """Why the configured data gives no figures."""
    if local_data.loading():
        st.info(LOADING_NOTICE)
        return
    st.warning(f"{local_data.label()}未載入：{data.problem}")
    st.info(f"{NOT_ENABLED}（{NO_DATA}）。")


def no_figures(data: local_data.LocalData) -> bool:
    """True, and why is said, when a loaded game has no draws to work on."""
    if data.problem:
        data_problem(data)
    elif not data.draws:
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。")
    else:
        return False
    return True


def _window(data: local_data.LocalData, game: str) -> Sequence[Draw] | None:
    """The chosen part of the segment: newest periods, everything, or from-to."""
    left, right = st.columns(2, gap="medium")
    with left:
        choice = st.selectbox("統計週期", WINDOW_CHOICES, format_func=_window_name,
                              key=init("w_stats_window", 0))
    if choice == CUSTOM_WINDOW:
        with right, st.grid(2, min_column_width=150, gap="xsmall"):
            span = period_span((f"w_stats_{game}_from", f"w_stats_{game}_to"),
                               [d.period for d in data.draws], CUSTOM_PRESET)
        return None if span is None else data.draws[span[0]:span[1]]
    if choice > len(data.draws):
        st.warning(f"本段只有 {len(data.draws):,} 期，不足 {choice} 期；以下為全部 "
                   f"{len(data.draws):,} 期。")
    return data.draws[-choice:]  # 0 keeps everything


def _window_name(value: int) -> str:
    return "自訂統計區間" if value == CUSTOM_WINDOW else window_name(value)


def _gap(value: int | None) -> str:
    return "未出現" if value is None else str(value)


def _ranking(title: str, rows: Sequence[tuple[int, str]], column: str) -> None:
    st.markdown(f"**{title}**")
    st.table([{"名次": str(rank), "號碼": f"{x:02d}", column: text}
              for rank, (x, text) in enumerate(rows, 1)], hide_index=True)


def _frequency(stats: MainStats, n: int) -> None:
    expected = stats.periods * PICK / n
    left, right = st.columns(2, gap="medium")
    with left:
        st.markdown("**號碼熱力圖：出現次數**")
        charts.heat(stats.frequency, "出現次數", "次", "0", "各號碼出現次數熱力圖")
    with right:
        st.markdown("**號碼熱力圖：遺漏期數**")
        charts.heat(stats.gaps, "遺漏", "期", "未出現", "各號碼遺漏期數熱力圖")
    st.markdown("**號碼出現次數**")
    charts.bars([f"{x:02d}" for x in stats.frequency], list(stats.frequency.values()),
                "號碼", "次數", "各號碼出現次數長條圖", expected=expected)
    st.caption(f"虛線是均勻隨機下每個號碼的期望次數 {expected:.1f}。"
               "遺漏是距所選區間最後一期最近一次出現的期數（0＝最後一期有開出）。")

    st.markdown("**排行**")
    share = {x: f"{c:,}（{c / stats.periods:.1%}）" for x, c in stats.frequency.items()}
    # ties: the smaller number first, in every list
    most = sorted(stats.frequency, key=lambda x: (-stats.frequency[x], x))[:TOP]
    least = sorted(stats.frequency, key=lambda x: (stats.frequency[x], x))[:TOP]
    longest = sorted(stats.gaps, key=lambda x: (stats.gaps[x] is not None,
                                                -(stats.gaps[x] or 0), x))[:TOP]
    with st.grid(3, min_column_width=250, gap="small") as grid:
        with grid.cell():
            _ranking(f"次數最多 {TOP} 個", [(x, share[x]) for x in most], "次數（占期數）")
        with grid.cell():
            _ranking(f"次數最少 {TOP} 個", [(x, share[x]) for x in least], "次數（占期數）")
        with grid.cell():
            _ranking(f"遺漏最久 {TOP} 個", [(x, _gap(stats.gaps[x])) for x in longest], "遺漏期數")
    st.caption(SHARE_NOTE)
    with st.expander("全部號碼數值表", key="frequency_table"):
        st.table([{"號碼": f"{x:02d}", "次數": count, "占期數": f"{count / stats.periods:.2%}",
                   "遺漏": _gap(stats.gaps[x])} for x, count in stats.frequency.items()],
                 hide_index=True)


def _distribution(title: str, label: str, names: Sequence[object], values: Sequence[int],
                  column: str = "期數") -> None:
    st.markdown(f"**{title}**")
    charts.bars([str(name) for name in names], values, label, column, title)


def _shape(stats: MainStats, n: int) -> None:
    starts = [z for z in ZONE_STARTS if z <= n]
    ends = [*(z - 1 for z in starts[1:]), n]
    low, high = min(stats.sums), max(stats.sums)
    edges = range(low // SUM_STEP * SUM_STEP, high + 1, SUM_STEP)
    figures = (
        ("奇偶：一期裡的奇數個數", "奇數個數", range(PICK + 1), stats.odd_counts, "期數"),
        ("連號：一期裡最長的連續號碼個數", "最長連號", range(1, PICK + 1), stats.longest_runs, "期數"),
        ("區段：各區段開出的號碼總數", "區段",
         [f"{a:02d}～{b:02d}" for a, b in zip(starts, ends)], stats.zone_numbers, "號碼數"),
        ("區段：一期分散到幾段", "段數", range(1, len(ZONE_STARTS) + 1), stats.zones_used, "期數"),
        ("區段：一期裡單一區段最多幾個", "個數", range(1, PICK + 1), stats.zone_peaks, "期數"),
        (f"和值：每 {SUM_STEP} 為一組", f"各組起點（例：100＝100～{99 + SUM_STEP}）", list(edges),
         [sum(c for s, c in stats.sums.items() if e <= s < e + SUM_STEP) for e in edges], "期數"),
    )
    with st.grid(2, min_column_width=300, gap="small") as grid:
        for figure in figures:
            with grid.cell():
                _distribution(*figure)
    st.caption(f"平均和值 {stats.sum_mean:.1f}，最小 {low}，最大 {high}。")
    with st.expander("分布數值表", key="shape_table"), \
            st.grid(3, min_column_width=230, gap="small") as grid:
        for title, label, names, values, column in figures:
            with grid.cell():
                st.markdown(f"**{title}**")
                st.table([{label: str(name), column: value}
                          for name, value in zip(names, values)], hide_index=True)


def _pairs(stats: MainStats, n: int) -> None:
    pairs = sorted(((stats.cooccurrence[i][j], i + 1, j + 1)
                    for i in range(n) for j in range(i + 1, n)),
                   key=lambda p: (-p[0], p[1], p[2]))[:TOP]
    st.markdown(f"**共現：同一期開出次數最多的 {TOP} 對**")
    st.table([{"名次": str(rank), "配對": f"{i:02d}、{j:02d}", "次數": count}
              for rank, (count, i, j) in enumerate(pairs, 1)], hide_index=True)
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


def _not_counted(data: local_data.LocalData, game: str, last_date: str) -> None:
    """Says when draws after the sample are not in these figures (L-A00 8121775972)."""
    health = local_data.current_health(game)
    if health is None or health.problem:
        st.warning(f"資料狀態無法確認：以下數字截至 {last_date}，之後可能另有開獎。")
        return
    newer = health.daily_draw and health.daily_draw["period"] > data.last_period
    if newer or (health.drawn and health.drawn[-1] > last_date):
        st.warning(f"以下數字截至 {last_date}（該日為止，不是目前的冷熱或遺漏）；之後的開獎"
                   f"未納入，其中應入庫而未入庫 {len(health.overdue):,} 期。")


def data_warnings(data: local_data.LocalData, game: str, last_date: str) -> None:
    """What limits figures calculated up to last_date; the extra panels say the same."""
    if data.newer_unverified:
        st.warning("資料檔另有較新但未通過驗證的期別，未納入。")
    if data.stale:
        st.warning("資料最新一期距今超過 7 天。")
    _not_counted(data, game, last_date)
    for note in data.notes:
        st.caption(note)


def _show(data: local_data.LocalData, game: str) -> bool:
    """True when figures of the data are shown."""
    draws = _window(data, game)
    if draws is None:
        return False
    stats = main_statistics(draws, game)
    if stats.error is not None:  # not reachable with a parsed, non-empty segment
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。")
        return False
    st.info(f"樣本 {stats.periods:,} 期（期別 {stats.first_period}～{stats.last_period}，"
            f"開獎日期 {stats.first_date}～{stats.last_date}）；資料截止 {stats.last_date}。")
    if data.corroborated_boundaries:
        st.caption("只計最新的連續區段，不跨缺期或未接合的邊界合併。")
        corroborated_warning("本段歷史", data.corroborated_boundaries)
    else:
        st.caption("只計最新已驗證的連續區段，不跨缺期或未確認的邊界合併。")
    data_warnings(data, game, stats.last_date)
    n = GAMES[game].n
    _frequency(stats, n)
    _shape(stats, n)
    left, right = st.columns(2, gap="medium")
    with left:
        _pairs(stats, n)
    with right:
        _uniformity(stats)
    indicator_view.render(game, draws)
    return True


def render() -> list[str]:
    """Call only when a data directory is configured. The games whose figures are shown."""
    st.subheader("主號分布（第一區）")
    st.caption("歷史描述，不是預測，也不影響選號或中獎機率；不含特別號與第二區。")
    game = st.radio("彩種", list(GAMES), format_func=GAME_NAMES.__getitem__,
                    horizontal=True, key=init("w_stats_game", "L"))
    data = local_data.current(game)
    if data is None:
        return []
    if data.problem:
        data_problem(data)
        return []
    return [game] if _show(data, game) else []

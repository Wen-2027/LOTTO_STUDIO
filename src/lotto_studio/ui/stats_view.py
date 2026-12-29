"""Independent panels for the Lotto special number and the Power second zone (SPEC 4.1)."""
from __future__ import annotations

from typing import Sequence

import streamlit as st

from ..domain.games import GAMES
from ..domain.models import Draw
from ..stats import DEFAULT_EXTRA_PARAMS, ExtraStats, extra_statistics
from . import charts, local_data
from .main_stats_view import data_warnings
from .messages import translate
from .texts import LOADING_NOTICE, NO_DATA, NOT_ENABLED
from .widgets import capped_input, corroborated_warning, init, window_input

PANELS = {"L": "大樂透特別號", "P": "威力彩第二區"}


def history(game: str) -> Sequence[Draw]:
    """Latest verified segment of the local private data; empty when there is none."""
    data = local_data.current(game)
    return () if data is None else data.draws


def _show(stats: ExtraStats) -> None:
    st.caption(f"樣本 {stats.sample_periods} 期（缺值 {stats.missing_periods} 期不計入分母）；"
               f"期間 {stats.first_period}～{stats.last_period}，資料截止 {stats.last_date}。")
    hot, cold = set(stats.hot or ()), set(stats.cold or ())
    st.markdown("**出現次數熱力圖**")
    charts.heat(stats.frequency, "出現次數", "次", "0", "出現次數熱力圖")
    st.table([{
        "號碼": f"{x:02d}",
        "次數": count,
        "遺漏": "未出現" if stats.gaps[x] is None else str(stats.gaps[x]),
        "冷熱": "熱" if x in hot else "冷" if x in cold else "",
    } for x, count in stats.frequency.items()], hide_index=True,
             height=360 if len(stats.frequency) > 10 else "content")
    params = stats.params
    assert params is not None
    overdue = "、".join(f"{x:02d}" for x in stats.overdue) or "無"
    st.markdown(f"- 遺漏 {params.theta} 期以上：{overdue}")
    for name, rate, hits in (("鄰號率", stats.neighbour_rate, stats.neighbour_hits),
                             ("重號率", stats.repeat_rate, stats.repeat_hits)):
        value = "無可比較的相鄰期" if rate is None else f"{rate:.2%}（{hits}／{stats.pair_count}）"
        st.markdown(f"- {name}：{value}")
    for message in stats.messages:
        st.caption(translate(message))


def _panel(game: str) -> bool:
    """True when figures of the data are shown."""
    default, pool = DEFAULT_EXTRA_PARAMS[game], GAMES[game].extra_n
    prefix = f"w_x_{game}_"
    draws = history(game)
    data = local_data.current(game)
    if data is not None:
        corroborated_warning("本段歷史", data.corroborated_boundaries)
    if not draws:  # inputs stay visible but must not look usable
        st.info(LOADING_NOTICE if local_data.loading() else f"{NOT_ENABLED}（{NO_DATA}）。")
    off = not draws
    window = window_input("統計週期", prefix, default.W, off)
    fields = (("hot_n", "熱號取前幾名", default.hot_n, 1, pool - 1),
              ("cold_n", "冷號取後幾名", default.cold_n, 1, pool - 1),
              ("theta", "幾期以上未開出算遺漏", default.theta, 1, 200),
              ("r", "鄰號距離", default.r, 1, 5))
    with st.grid(2, min_column_width=130, gap="xsmall", vertical_alignment="bottom"):
        params = {name: capped_input(label, label, low, high, init(prefix + name, value), off)
                  for name, label, value, low, high in fields}
    if off:
        return False
    stats = extra_statistics(draws, game, {"W": window, **params})
    if stats.error is None:
        if data is not None:  # each game's own, whichever the main radio shows (T-177)
            data_warnings(data, game, stats.last_date)
        _show(stats)
        return True
    elif stats.error.value == "DATA_UNAVAILABLE":
        reasons = "".join(translate(m) for m in stats.messages)
        st.info(f"{NO_DATA}。{reasons}")
    else:
        st.error("設定有誤：" + "；".join(translate(m) for m in stats.messages))
    return False


def render() -> list[str]:
    """The games whose figures are shown: the page attributes their data."""
    st.subheader("特別號／第二區獨立統計")
    st.caption("各自計算、參數獨立，不混入第一區號碼；只是歷史描述，不影響選號。")
    shown = []
    for column, (game, title) in zip(st.columns(2, gap="medium"), PANELS.items()):
        with column, st.container(border=True):
            st.markdown(f"**{title}**")
            if _panel(game):
                shown.append(game)
    return shown

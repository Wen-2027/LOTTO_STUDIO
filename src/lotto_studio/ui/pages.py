"""Pages that need draw data: without quality-checked data, no figures of any kind.

Each view is imported when its page is first shown, so the first page does not pay for
them at cold start (T-96).
"""
from __future__ import annotations

import streamlit as st

from . import local_data
from .flags import RESEARCH_FLAG, RESEARCH_PAGE, research_enabled  # noqa: F401 (re-exported)
from .texts import NO_DATA, NOT_ENABLED


def research() -> None:
    from . import research_view
    research_view.render()


def statistics() -> None:
    st.header("歷史統計")
    games: list[str] = []
    if local_data.configured():
        from . import main_stats_view
        games = main_stats_view.render()
    else:
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。")
    from . import stats_view
    games += stats_view.render()
    if games:  # one attribution for the whole page (T-123)
        from .attribution import attribution_line
        attribution_line(*games)


def backtest() -> None:
    st.header("策略回測")
    if local_data.configured():
        from . import backtest_view
        backtest_view.render()
    else:
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。")


def data_health() -> None:
    from .. import version
    st.header("資料健康")
    running = version.line()
    st.caption(running)  # also without data: which code runs (T-238)
    if local_data.configured():
        from . import health_view
        health_view.render(running)
    else:
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。")

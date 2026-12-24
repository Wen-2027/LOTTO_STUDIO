"""Pages that need draw data: without quality-checked data, no figures of any kind."""
from __future__ import annotations

import streamlit as st

from . import health_view, local_data, main_stats_view, stats_view
from .texts import NO_DATA, NOT_ENABLED


def statistics() -> None:
    st.header("統計")
    if local_data.configured():
        main_stats_view.render()
    else:
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。")
    stats_view.render()


def backtest() -> None:
    st.header("回測")
    st.info(f"{NOT_ENABLED}（{NO_DATA}）。")


def data_health() -> None:
    st.header("資料健康")
    if local_data.configured():
        health_view.render()
    else:
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。")

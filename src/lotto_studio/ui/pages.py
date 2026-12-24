"""Pages that have no quality-checked data yet: no sample figures of any kind."""
from __future__ import annotations

import streamlit as st

from . import stats_view
from .texts import NO_DATA, NOT_ENABLED


def statistics() -> None:
    st.header("統計")
    st.info(f"{NOT_ENABLED}（{NO_DATA}）。")
    stats_view.render()


def backtest() -> None:
    st.header("回測")
    st.info(f"{NOT_ENABLED}（{NO_DATA}）。")


def data_health() -> None:
    st.header("資料健康")
    st.info(f"{NOT_ENABLED}（{NO_DATA}）。")

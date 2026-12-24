"""Pages that have no quality-checked data yet: no figures of any kind are shown."""
from __future__ import annotations

import streamlit as st

from .texts import NO_DATA


def statistics() -> None:
    st.header("統計")
    st.info(NO_DATA)


def backtest() -> None:
    st.header("回測")
    st.info(NO_DATA)


def data_health() -> None:
    st.header("資料健康")
    st.info(NO_DATA)

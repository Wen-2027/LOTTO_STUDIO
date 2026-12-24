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


def prize_check() -> None:
    st.header("對獎")
    st.info(NO_DATA)
    st.write("對獎功能尚未提供：獎級規則尚未對照官方原文完成查證（NOT VERIFIED）。"
             "兌獎請以發行機構公告為準。")


def data_health() -> None:
    st.header("資料健康")
    st.info(NO_DATA)

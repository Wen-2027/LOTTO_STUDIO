"""Page frame: navigation, pages and the fixed footer."""
from __future__ import annotations

import streamlit as st

from . import pages, prize_view, selection, upload_guard
from .texts import FOOTER

PAGES = {
    "選號": selection.render,
    "統計": pages.statistics,
    "回測": pages.backtest,
    "對獎": prize_view.render,
    "資料健康": pages.data_health,
}


def keep_widget_values() -> None:
    """Streamlit drops the state of widgets not drawn in a run; re-assigning keeps it."""
    for key in list(st.session_state):
        if isinstance(key, str) and key.startswith("w_"):
            st.session_state[key] = st.session_state[key]


def main() -> None:
    upload_guard.install()
    st.set_page_config(page_title="LOTTO STUDIO", layout="centered")
    keep_widget_values()
    st.title("LOTTO STUDIO")
    page = st.radio("頁面", list(PAGES), horizontal=True, key="w_page",
                    label_visibility="collapsed")
    PAGES[page]()
    st.divider()
    st.caption(FOOTER)

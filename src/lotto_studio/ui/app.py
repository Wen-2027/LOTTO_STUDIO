"""Page frame: navigation, pages and the fixed footer."""
from __future__ import annotations

import streamlit as st

from . import local_data, owner_gate, pages, prize_view, selection
from .texts import FOOTER, LOCAL_DATA_NOTICE, NO_DATA_NOTICE, REMOTE_DATA_NOTICE
from .widgets import init

PAGES = {
    "策略選號": selection.render,
    "歷史統計": pages.statistics,
    "策略回測": pages.backtest,
    "歷史對獎": prize_view.render,
    "資料健康": pages.data_health,
}


def keep_widget_values() -> None:
    """Streamlit drops the state of widgets not drawn in a run; re-assigning keeps it."""
    for key in list(st.session_state):
        if isinstance(key, str) and key.startswith("w_"):
            st.session_state[key] = st.session_state[key]


def main() -> None:
    st.set_page_config(page_title="LOTTO STUDIO", layout="wide")
    keep_widget_values()
    st.title("LOTTO STUDIO")
    st.caption(FOOTER)  # also at the foot; here so that it is on the first screen
    if local_data.remote():
        st.info(REMOTE_DATA_NOTICE)
        owner_gate.panel()  # login or logout; local_data checks the gate again itself
    else:
        st.info(LOCAL_DATA_NOTICE if local_data.configured() else NO_DATA_NOTICE)
    page = st.segmented_control("頁面", list(PAGES), required=True, wrap=True, size="large",
                                key=init("w_page", next(iter(PAGES))), label_visibility="collapsed")
    PAGES[page]()
    st.divider()
    st.caption(FOOTER)

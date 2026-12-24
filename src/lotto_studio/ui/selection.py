"""Selection page: build the request, call the engine, render the response."""
from __future__ import annotations

import streamlit as st

from ..engine import generate
from . import records_view, results
from .panel import build_request
from .records import from_result


def _save(rows: list) -> None:
    records_view.add(rows)
    st.session_state["saved_result"] = True


def render() -> None:
    request = build_request()
    if st.button("產生號碼", type="primary", width="stretch"):
        with st.spinner("計算中……"):
            st.session_state["last_result"] = (request, generate(request))
        st.session_state.pop("saved_result", None)
    if last := st.session_state.get("last_result"):
        used, response = last
        if used != request:
            st.info("設定已變更；下面是上一次產生的結果。要套用新設定請再按一次「產生號碼」。")
        results.render(used, response)
        if response.tickets:
            st.button("存入我的紀錄", on_click=_save, args=(from_result(used, response),),
                      disabled=st.session_state.get("saved_result", False))
    st.divider()
    records_view.render()

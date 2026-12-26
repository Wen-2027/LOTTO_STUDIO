"""Relaxation order editor: pick one condition and move it (works with one thumb)."""
from __future__ import annotations

from typing import Any, Mapping

import streamlit as st

from ..domain.conditions import DEFAULT_RELAX_ORDER
from .texts import condition_label


def current_order() -> list[str]:
    return st.session_state.setdefault("relax_order", list(DEFAULT_RELAX_ORDER))


def _move(offset: int) -> None:
    order, cid = list(current_order()), st.session_state["w_order_pick"]
    index = order.index(cid)
    order.insert(min(max(index + offset, 0), len(order) - 1), order.pop(index))
    st.session_state["relax_order"] = order


def _reset() -> None:
    st.session_state["relax_order"] = list(DEFAULT_RELAX_ORDER)


def render(conditions: Mapping[str, Any], mode: str) -> list[str]:
    order = current_order()
    st.subheader("放寬順序（自動放寬時使用）")
    with st.container(border=True, gap="xsmall"):
        if mode != "auto_relax":
            st.caption("目前是嚴格模式，不會放寬任何條件。")
        st.caption("只有證明無解時，才由上往下依序放寬；步幅與次數固定。"
                   "鎖定、停用或因缺資料暫停的條件會略過。S01 只改權重，不在序列中。")
        lines = []
        for index, cid in enumerate(order, 1):
            condition = conditions[cid]
            note = ("（停用，略過）" if not condition["enabled"]
                    else "（鎖定，略過）" if condition["locked"] else "")
            lines.append(f"**{index}** {condition_label(cid)}{note}")
        st.markdown("　".join(lines))
        st.selectbox("要移動的條件", list(DEFAULT_RELAX_ORDER), format_func=condition_label,
                     key="w_order_pick")
        with st.container(horizontal=True, gap="xsmall"):
            st.button("上移", on_click=_move, args=(-1,))
            st.button("下移", on_click=_move, args=(1,))
            st.button("移到最前", on_click=_move, args=(-len(order),))
            st.button("移到最後", on_click=_move, args=(len(order),))
        st.button("還原原順序", on_click=_reset, disabled=order == list(DEFAULT_RELAX_ORDER))
    return list(order)

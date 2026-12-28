"""Small shared widget helpers.

Keys starting with "w_" keep their value across page and game switches
(see app.keep_widget_values).
"""
from __future__ import annotations

from typing import Any, Sequence

import streamlit as st

from ..domain.conditions import S06_MAX_W, S06_MIN_W
from .texts import CUSTOM_WINDOW, WINDOW_CHOICES, corroborated_notice, window_name


def init(key: str, value: Any) -> str:
    if key not in st.session_state:
        st.session_state[key] = value
    return key


def capped_input(name: str, label: str, low: int, high: int, key: str,
                 disabled: bool = False) -> int:
    """A whole number held to ``low``..``high``; ``key`` must already have a value (see init).

    No min_value or max_value on the widget: a number typed outside them would stay on screen
    in red while the old result stands. It is brought back to the limit on the next run, and
    the page says so.
    """
    value = st.session_state[key]
    if (held := min(max(value, low), high)) != value:
        st.caption(f"{name}已調整為{'目前上限' if value > high else '下限'} {held}。")
        st.session_state[key] = held
    return int(st.number_input(label, step=1, key=key, disabled=disabled))


def corroborated_warning(subject: str, years: Sequence[int]) -> None:
    """Nothing when the history crosses no such boundary (D-052)."""
    if years:
        st.warning(corroborated_notice(subject, years))


def window_input(label: str, prefix: str, default: int, disabled: bool = False) -> int:
    """Preset periods, full history (0) or a custom count."""
    choice = st.selectbox(label, WINDOW_CHOICES, format_func=window_name,
                          key=init(prefix + "Wsel", default), disabled=disabled)
    if choice != CUSTOM_WINDOW:
        return choice
    return capped_input("自訂期數", "自訂期數", S06_MIN_W, S06_MAX_W,
                        init(prefix + "Wcustom", default or 50), disabled)


def period_span(keys: tuple[str, str], periods: Sequence[str], preset: int) -> tuple[int, int] | None:
    """[start, stop) between two chosen periods of one segment, or None: not a range."""
    for key, value in zip(keys, (periods[-min(preset, len(periods))], periods[-1])):
        if st.session_state.get(key, value) not in periods:  # the data changed
            del st.session_state[key]
        init(key, value)
    first = st.selectbox("起始期別", periods[::-1], key=keys[0])
    last = st.selectbox("結束期別", periods[::-1], key=keys[1])
    start, stop = periods.index(first), periods.index(last) + 1
    if start >= stop:
        st.error("起始期別晚於結束期別，請重新選擇。")
        return None
    return start, stop

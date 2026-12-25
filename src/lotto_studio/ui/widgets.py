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
    return int(st.number_input("自訂期數", S06_MIN_W, S06_MAX_W, step=1,
                               key=init(prefix + "Wcustom", default or 50), disabled=disabled))

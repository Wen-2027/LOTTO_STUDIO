"""Small shared widget helpers.

Keys starting with "w_" keep their value across page and game switches
(see app.keep_widget_values).

A page that reconnects to a new session (server restart, long disconnect) sends the values
on its screen with the first tap. A default written first would discard them, the tap with
them (T-114), so those values are taken instead.
"""
from __future__ import annotations

from typing import Any, Sequence

import streamlit as st
from streamlit.runtime.scriptrunner import get_script_run_ctx
from streamlit.runtime.state.common import user_key_from_element_id

from ..domain.conditions import S06_MAX_W, S06_MIN_W
from .texts import CUSTOM_WINDOW, WINDOW_CHOICES, corroborated_notice, window_name


ADOPTED = "session_adopted"  # keys drawn with what a reconnecting browser sent
_BEGUN, _BROUGHT = "session_begun", "session_brought"


def session_begin() -> None:
    """Before anything reads a setting: note what the browser brought to a new session.
    A newly opened page brings nothing. Streamlit has no public reading of this, hence
    the internal calls (requirements.txt pins the version; test_resume.py covers them)."""
    state = st.session_state
    if state.get(_BEGUN):
        return
    state[_BEGUN] = True
    brought = {}  # key -> a slider's numbers, else None
    for sent in get_script_run_ctx().session_state.get_widget_states():
        key = user_key_from_element_id(sent.id)
        kind = sent.WhichOneof("value")
        if kind is None or key is None or not key.startswith("w_"):
            continue  # nothing brought: the default, as capped_input needs a value to read
        brought[key] = list(sent.double_array_value.data) if kind == "double_array_value" else None
        if kind in ("bool_value", "int_value", "double_value"):
            # needs no widget to be read, and some are read before theirs is drawn
            value = getattr(sent, kind)
            state[key] = int(value) if kind == "double_value" and value.is_integer() else value
    state[_BROUGHT] = brought


def session_settled() -> None:
    """End of a completed run: from here on a missing key takes its default."""
    st.session_state.pop(_BROUGHT, None)


def init(key: str, value: Any, disabled: bool = False) -> str:
    """The widget's key, its default in place unless the browser brought a value."""
    state = st.session_state
    brought = state.get(_BROUGHT, {})
    # st.slider takes its shape (one number or a range) from the value here, so write it
    if (numbers := brought.get(key)) is not None and key not in state:
        ranged = isinstance(value, (list, tuple))
        if len(numbers) == (2 if ranged else 1):
            state[key] = tuple(map(int, numbers)) if ranged else numbers[0]
    if key in brought and (key in state or not disabled):
        if not disabled:
            state.setdefault(ADOPTED, set()).add(key)  # the widget, or a line above, has it
    elif key not in state:
        # also a disabled widget: Streamlit drops what the browser says it holds
        state[key] = value
    return key


def capped_input(name: str, label: str, low: int, high: int, key: str,
                 disabled: bool = False) -> int:
    """A whole number held to ``high``; ``key`` must already have a value (see init).

    No max_value on the widget: a larger number typed in would stay on screen in red while the
    old result stands. It is brought back to the limit on the next run, and the page says so.
    """
    if st.session_state[key] > high:
        st.caption(f"{name}已調整為目前上限 {high}。")
        st.session_state[key] = high
    return int(st.number_input(label, low, step=1, key=key, disabled=disabled))


def corroborated_warning(subject: str, years: Sequence[int]) -> None:
    """Nothing when the history crosses no such boundary (D-052)."""
    if years:
        st.warning(corroborated_notice(subject, years))


def window_input(label: str, prefix: str, default: int, disabled: bool = False) -> int:
    """Preset periods, full history (0) or a custom count."""
    choice = st.selectbox(label, WINDOW_CHOICES, format_func=window_name,
                          key=init(prefix + "Wsel", default, disabled), disabled=disabled)
    if choice != CUSTOM_WINDOW:
        return choice
    return capped_input("自訂期數", "自訂期數", S06_MIN_W, S06_MAX_W,
                        init(prefix + "Wcustom", default or 50, disabled), disabled)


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

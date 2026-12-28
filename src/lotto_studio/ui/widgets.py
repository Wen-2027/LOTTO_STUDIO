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
from ..domain.games import GAMES, PICK
from .texts import (CUSTOM_WINDOW, GAME_NAMES, LAYER_NAMES, MODE_NAMES, SCOPE_NAMES,
                    WINDOW_CHOICES, corroborated_notice, ratio_name, window_name)


ADOPTED = "session_adopted"  # settings taken from what a reconnecting browser sent
_BEGUN, _BROUGHT = "session_begun", "session_brought"
# The browser holds a choice as the label shown. The settings' labels are read back here, by
# key, so that a setting whose page is not the one tapped is not lost with its widget.
_CHOICES = {"_game": GAME_NAMES, "w_layer": LAYER_NAMES, "w_mode": MODE_NAMES,
            "w_include_scope": SCOPE_NAMES,
            **{key: {v: window_name(v) for v in WINDOW_CHOICES} for key in ("_Wsel", "_window")}}
_LISTS = {"_big": {ratio_name(i): i for i in range(PICK + 1)},
          **{key: {str(n): n for n in range(max(g.n for g in GAMES.values()) + 1)}
             for key in ("_include", "_exclude", "_include2", "_exclude2", "_previous", "_tails")}}


def _setting(key: str, sent: Any) -> Any:
    """The value of one widget state of the browser; None: only its widget can read it."""
    kind = sent.WhichOneof("value")
    if kind == "bool_value":
        return sent.bool_value
    if kind in ("int_value", "double_value"):
        number = getattr(sent, kind)
        return int(number) if kind == "double_value" and number.is_integer() else number
    if kind == "double_array_value":  # a slider: a range of whole numbers, or one weight
        numbers = list(sent.double_array_value.data)
        if len(numbers) == 2:
            return tuple(map(int, numbers))
        return numbers[0] if len(numbers) == 1 else None
    if kind == "string_value":
        labels = [sent.string_value]
    elif kind == "string_array_value":
        labels = list(sent.string_array_value.data)
    else:
        return None
    if key == "w_seed":
        return sent.string_value
    for suffix, names in _CHOICES.items():
        if key.endswith(suffix):
            found = [value for value, name in names.items() if labels == [name]]
            return found[0] if found else None
    for suffix, numbers in _LISTS.items():
        if key.endswith(suffix) and all(label in numbers for label in labels):
            return [numbers[label] for label in labels]
    return None


def session_begin() -> None:
    """Before anything reads a setting: take what the browser brought to a new session.
    A newly opened page brings nothing. Streamlit has no public reading of this, hence
    the internal calls (requirements.txt pins the version; test_resume.py covers them)."""
    state = st.session_state
    if state.get(_BEGUN):
        return
    state[_BEGUN] = True
    brought, taken = set(), set()
    for sent in get_script_run_ctx().session_state.get_widget_states():
        key = user_key_from_element_id(sent.id)
        if sent.WhichOneof("value") is None or key is None or not key.startswith("w_"):
            continue  # nothing brought: the default, as capped_input needs a value to read
        brought.add(key)
        if (value := _setting(key, sent)) is not None:
            state[key] = value
            taken.add(key)
    state[_BROUGHT], state[ADOPTED] = brought, taken


def session_settled() -> None:
    """End of a completed run: from here on a missing key takes its default."""
    st.session_state.pop(_BROUGHT, None)


def init(key: str, value: Any) -> str:
    """The widget's key, its default in place unless the browser brought a value."""
    if key not in st.session_state and key not in st.session_state.get(_BROUGHT, ()):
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

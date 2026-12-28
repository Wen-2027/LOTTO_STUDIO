"""Download / import of the personal settings file."""
from __future__ import annotations

from typing import Any, Mapping

import streamlit as st

from ..domain.conditions import CONDITION_IDS, Condition
from ..domain.models import Request, parse_request
from .limits import DEFAULT_TICKETS
from .profile import ProfileError, parse_profile
from .texts import CUSTOM_WINDOW, DOWNLOAD_HINT, GAME_NAMES, WINDOW_CHOICES


def apply(request: Request) -> None:
    """Write validated settings into the widget state (only before the widgets are drawn)."""
    state, code = st.session_state, request.game.code
    state["w_game"] = code
    state["w_m"] = request.m
    state["w_mode"] = request.mode
    state["w_h4"] = request.h4_disjoint
    if request.game.second_n:
        state["w_h6"] = request.h6_second_disjoint
    state["relax_order"] = list(request.relax_order)
    state[f"w_{code}_include"] = list(request.include)
    state[f"w_{code}_exclude"] = list(request.exclude)
    state[f"w_{code}_tails"] = []  # the request holds numbers only
    if request.game.second_n:
        state[f"w_{code}_include2"] = list(request.include_second)
        state[f"w_{code}_exclude2"] = list(request.exclude_second)
    state["w_include_scope"] = request.include_scope
    write_conditions(code, request.conditions)


def write_conditions(code: str, conditions: Mapping[str, Condition]) -> None:
    """Widget state of the 14 strategies of one game (only before the widgets are drawn)."""
    state = st.session_state
    for cid in CONDITION_IDS:
        condition = conditions[cid]
        prefix = f"w_{code}_{cid}_"
        state[prefix + "enabled"] = condition.enabled
        state[prefix + "locked"] = condition.locked
        for name, value in condition.params.items():
            if cid == "S06" and name == "W":
                preset = value in WINDOW_CHOICES
                state[prefix + "Wsel"] = value if preset else CUSTOM_WINDOW
                if not preset:
                    state[prefix + "Wcustom"] = value
            elif name.endswith("range"):
                state[prefix + name] = tuple(value)  # type: ignore[arg-type]
            elif name == "big":
                state[prefix + name] = list(value)  # type: ignore[arg-type]
            else:
                state[prefix + name] = value


def reset(code: str) -> None:
    """Defaults of this game, from the same source the engine uses for omitted settings."""
    apply(parse_request({"game": code, "m": DEFAULT_TICKETS}))


def _import() -> None:
    upload: Any = st.session_state.get("profile_file")
    if upload is None:
        return
    try:
        request = parse_profile(upload.getvalue())
    except ProfileError as exc:
        st.session_state["profile_report"] = (False, f"未匯入，原設定不變：{exc}")
        return
    apply(request)
    st.session_state["profile_report"] = (
        True, f"已套用設定檔（{GAME_NAMES[request.game.code]}，{request.m} 注）。")


def render(profile: str) -> None:
    with st.expander("個人設定檔", key="profile_box"):
        st.caption("把目前設定存成 JSON 檔，下次再匯入。伺服器不保存；檔案不含號碼紀錄與歷史資料。")
        try:
            parse_profile(profile.encode("utf-8"))
        except ProfileError as exc:
            st.warning(f"目前設定不合法，暫時無法下載：{exc}")
        else:
            st.download_button("下載目前設定", profile, "lotto_profile.json",
                               "application/json", on_click="ignore")
            st.caption(DOWNLOAD_HINT)
        upload = st.file_uploader("匯入設定檔（JSON，上限 100 KB）", type=["json"],
                                  max_upload_size=1, key="profile_file")
        st.button("套用設定檔", on_click=_import, disabled=upload is None)
        if report := st.session_state.get("profile_report"):
            done, message = report
            (st.success if done else st.error)(message)

"""Input widgets. Returns the SPEC 5.1 request dict; validation is the engine's job.

Every widget key starts with "w_" so that values survive page and game switches
(see app.keep_widget_values).
"""
from __future__ import annotations

from typing import Any

import streamlit as st

from ..domain.conditions import CONDITION_IDS, default_conditions, param_bounds
from ..domain.games import GAMES, PICK, GameSpec
from . import pass_ratio
from .texts import (CONDITIONS, GAME_NAMES, MODE_NAMES, NEEDS_HISTORY, NO_DATA, PARAM_NAMES,
                    USER_INPUT, condition_label)

MAX_TICKETS_INPUT = 50


def _init(key: str, value: Any) -> str:
    if key not in st.session_state:
        st.session_state[key] = value
    return key


def _param_widget(game: GameSpec, cid: str, name: str, default: Any, disabled: bool) -> Any:
    key = _init(f"w_{game.code}_{cid}_{name}", default)
    label = PARAM_NAMES[cid, name]
    if name == "beta":
        return st.slider(label, 0.0, 4.0, step=0.1, key=key, disabled=disabled)
    low, high = param_bounds(game, cid)[name]
    if name.endswith("range"):
        return list(st.slider(label, low, high, key=key, disabled=disabled))
    return int(st.number_input(label, low, high, step=1, key=key, disabled=disabled))


def condition_card(game: GameSpec, cid: str) -> dict[str, Any]:
    default = default_conditions(game)[cid]
    with st.container(border=True):
        enabled = st.toggle(condition_label(cid),
                            key=_init(f"w_{game.code}_{cid}_enabled", default.enabled))
        st.caption(CONDITIONS[cid][1])
        if enabled and cid in NEEDS_HISTORY:
            st.warning(f"{NO_DATA}：啟用此條件後無法產生號碼。")
        # lock and parameters stay visible while the condition is off, but cannot be changed
        locked = st.checkbox("鎖定（自動放寬時也不更動）",
                             key=_init(f"w_{game.code}_{cid}_locked", default.locked),
                             disabled=not enabled)
        params = {name: _param_widget(game, cid, name, value, not enabled)
                  for name, value in default.params.items()}
    if not enabled:
        return {"enabled": False}
    return {"enabled": True, "locked": locked, "params": params}


def _previous_draw(game: GameSpec, needed: list[str]) -> dict[str, list[int]] | None:
    numbers = st.multiselect(
        f"上期第一區號碼（{USER_INPUT}，6 個）", list(range(1, game.n + 1)),
        key=_init(f"w_{game.code}_previous", []), max_selections=PICK,
        placeholder="請自行查詢後選入 6 個號碼")
    if needed and len(numbers) != PICK:
        names = "、".join(condition_label(c) for c in needed)
        st.info(f"{names}需要上一期號碼。請在上方輸入 6 個號碼，或關閉該條件"
                f"（已選 {len(numbers)} 個）。本工具不會代填號碼。")
    return {"main": sorted(numbers)} if numbers else None


def _seed() -> Any:
    text = st.text_input("亂數種子（選填）", key=_init("w_seed", ""), max_chars=10,
                         help="留空則自動產生。相同設定與種子會得到相同結果。").strip()
    if not text:
        return None
    # anything that is not a plain integer is passed on for the engine to reject
    return int(text) if text.isascii() and text.isdigit() else text


def build_request() -> dict[str, Any]:
    code = st.radio("彩種", list(GAMES), format_func=GAME_NAMES.__getitem__,
                    horizontal=True, key=_init("w_game", "L"))
    game = GAMES[code]
    m = int(st.number_input("注數", 1, MAX_TICKETS_INPUT, step=1, key=_init("w_m", 1)))
    mode = st.radio("模式", list(MODE_NAMES), format_func=MODE_NAMES.__getitem__,
                    horizontal=True, key=_init("w_mode", "strict"))
    st.caption("嚴格：不更動任何條件。自動放寬：只有證明無解時，才依固定順序放寬未鎖定的條件並列出紀錄。")

    st.subheader("硬性條件（永不放寬）")
    st.caption(f"固定套用：號碼在 1～{game.n}、每注 {PICK} 個且不重複"
               + (f"、第二區在 1～{game.second_n}。" if game.second_n else "。")
               + "鎖定的軟性條件也視同硬性。")
    h4 = st.toggle(f"H4 跨組零重疊（開啟時最多 {game.n // PICK} 注）", key=_init("w_h4", True))
    st.caption("各注的第一區號碼互不重複。關閉後仍不會出現完全相同的兩注。")
    h6 = True
    if game.second_n:
        h6 = st.toggle("H6 第二區跨組不重複", key=_init("w_h6", True))
        st.caption("各注的第二區號碼互不重複。")

    st.subheader("軟性條件")
    conditions = {"S01": condition_card(game, "S01")}
    previous_slot = st.container()
    with st.expander("其他軟性條件（S02～S14）"):
        for cid in CONDITION_IDS[1:]:
            conditions[cid] = condition_card(game, cid)
    needed = [c for c in ("S01", "S14") if conditions[c]["enabled"]]
    with previous_slot:
        previous = _previous_draw(game, needed)
    active = "、".join(condition_label(c) for c, v in conditions.items() if v["enabled"])
    st.caption(f"目前啟用的軟性條件：{active or '無'}")
    pass_ratio.render(code, conditions, previous)
    seed = _seed()

    request: dict[str, Any] = {
        "game": code, "m": m, "mode": mode, "h4_disjoint": h4,
        "conditions": conditions, "previous_draw": previous,
    }
    if game.second_n:
        request["h6_second_disjoint"] = h6
    if seed is not None:
        request["seed"] = seed
    return request

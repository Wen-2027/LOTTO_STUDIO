"""Selection settings. Returns the SPEC 5.1 request dict; validation is the engine's job."""
from __future__ import annotations

from typing import Any

import streamlit as st

from ..domain.conditions import CONDITION_IDS, default_conditions, param_bounds
from ..domain.games import GAMES, PICK, GameSpec
from . import local_data, order_view, pass_ratio, profile_view
from .limits import DEFAULT_TICKETS, ticket_cap
from .profile import build_profile
from .texts import (CONDITIONS, GAME_NAMES, MODE_NAMES, NEEDS_HISTORY, NEEDS_PREVIOUS, NOT_ENABLED,
                    PARAM_NAMES, USER_INPUT, condition_label, ratio_name, segment_name)
from .widgets import corroborated_warning, init, window_input

GROUPS = (("基本條件（S02～S05）", CONDITION_IDS[1:5]), ("進階條件（S06～S14）", CONDITION_IDS[5:]))


def _param_widget(game: GameSpec, cid: str, name: str, default: Any, disabled: bool) -> Any:
    prefix = f"w_{game.code}_{cid}_"
    label = PARAM_NAMES[cid, name]
    if cid == "S06" and name == "W":
        return window_input(label, prefix, default, disabled)
    if name == "big":
        key = init(prefix + name, list(default))
        chosen = st.pills(label, list(range(PICK + 1)), selection_mode="multi",
                          format_func=ratio_name, key=key, disabled=disabled)
        return sorted(chosen)
    key = init(prefix + name, default)
    if name in ("beta", "beta_prev"):
        return st.slider(label, 0.0, 4.0, step=0.1, key=key, disabled=disabled)
    low, high = param_bounds(game, cid)[name]
    if name.endswith("range"):
        return list(st.slider(label, low, high, key=key, disabled=disabled))
    return int(st.number_input(label, low, high, step=1, key=key, disabled=disabled))


def _data_status(data: local_data.LocalData | None) -> None:
    """Nothing at all when no private data directory is configured."""
    if data is None:
        return
    if data.problem:
        st.warning(f"{local_data.label()}未載入：{data.problem}依無資料狀態運作。")
        return
    years = data.corroborated_boundaries
    st.info(f"{local_data.label()}：最新{segment_name(years)} {len(data.history):,} 期"
            f"（期別 {data.first_period}～{data.last_period}），資料截止 {data.last_date}。")
    corroborated_warning("本段歷史", years)
    if data.newer_unverified:
        st.warning("資料檔另有較新但未通過驗證的期別，未納入；"
                   "上期號碼可能不是最近一期，可手動輸入覆蓋。")
    if data.stale:
        st.warning("資料最新一期距今超過 7 天；上期號碼可能不是最近一期，可手動輸入覆蓋。")
    for note in data.notes:
        st.caption(note)


def condition_card(game: GameSpec, cid: str, has_history: bool) -> dict[str, Any]:
    """All three fields, parameters included even while the condition is off."""
    default = default_conditions(game)[cid]
    with st.container(border=True):
        enabled = st.toggle(condition_label(cid),
                            key=init(f"w_{game.code}_{cid}_enabled", default.enabled))
        st.caption(CONDITIONS[cid][1])
        if cid in NEEDS_HISTORY and not has_history:
            st.caption(f":orange[{NOT_ENABLED}。啟用時本次會暫停此條件；鎖定時則停止選號。]")
        # lock and parameters stay visible while the condition is off, but cannot be changed
        needs_data = cid in NEEDS_HISTORY or cid in NEEDS_PREVIOUS
        locked = st.checkbox("鎖定（不放寬；缺資料時停止選號）" if needs_data else "鎖定（不放寬）",
                             key=init(f"w_{game.code}_{cid}_locked", default.locked),
                             disabled=not enabled)
        params = {name: _param_widget(game, cid, name, value, not enabled)
                  for name, value in default.params.items()}
    return {"enabled": enabled, "locked": locked, "params": params}


def _previous_draw(game: GameSpec, needed: list[str],
                   latest: local_data.LocalData | None) -> dict[str, list[int]] | None:
    numbers = st.multiselect(
        f"上期第一區號碼（{USER_INPUT}，6 個）", list(range(1, game.n + 1)),
        key=init(f"w_{game.code}_previous", []), max_selections=PICK,
        placeholder="請自行查詢後選入 6 個號碼")
    if latest is not None and not numbers:
        st.caption(f"未輸入時，使用{local_data.label()}末期（期別 {latest.last_period}，"
                   f"{latest.last_date}）的號碼。")
    elif needed and len(numbers) != PICK:
        names = "、".join(condition_label(c) for c in needed)
        empty = ("清空時本次會暫停這些條件，鎖定時則停止選號。本工具不會代填號碼。"
                 if latest is None else f"清空時改用{local_data.label()}末期的號碼。")
        st.info(f"{names}需要上一期號碼（已選 {len(numbers)} 個，需剛好 6 個或全部清空）。{empty}")
    return {"main": sorted(numbers)} if numbers else None


def _seed() -> Any:
    text = st.text_input("亂數種子（選填）", key=init("w_seed", ""), max_chars=10,
                         help="留空則自動產生。相同設定與種子會得到相同結果。").strip()
    if not text:
        return None
    # anything that is not a plain integer is passed on for the engine to reject
    return int(text) if text.isascii() and text.isdigit() else text


def _tickets_input(game: GameSpec) -> int:
    # the switches are drawn below, but their values are already in the session state
    h4 = st.session_state.get("w_h4", True)
    h6 = st.session_state.get("w_h6", True)
    cap = ticket_cap(game, h4, h6)
    key = init("w_m", DEFAULT_TICKETS)
    if st.session_state[key] > cap:
        st.caption(f"注數已由 {st.session_state[key]} 調整為目前上限 {cap}。")
        st.session_state[key] = cap
    return int(st.number_input(f"注數（目前上限 {cap}）", 1, cap, step=1, key=key))


def build_request() -> dict[str, Any]:
    code = st.radio("彩種", list(GAMES), format_func=GAME_NAMES.__getitem__,
                    horizontal=True, key=init("w_game", "L"))
    game = GAMES[code]
    data = local_data.current(code)
    _data_status(data)
    loaded = data if data is not None and not data.problem else None
    m = _tickets_input(game)
    mode = st.radio("模式", list(MODE_NAMES), format_func=MODE_NAMES.__getitem__,
                    horizontal=True, key=init("w_mode", "auto_relax"))
    st.caption("自動放寬：只有證明無解時，才依順序放寬未鎖定的條件並列出紀錄。嚴格：不更動任何條件。")

    st.subheader("硬性條件（永不放寬）")
    st.caption(f"固定套用：號碼在 1～{game.n}、每注 {PICK} 個且不重複"
               + (f"、第二區在 1～{game.second_n}。" if game.second_n else "。")
               + "鎖定的軟性條件也視同硬性。")
    h4 = st.toggle("H4 跨組零重疊", key=init("w_h4", True))
    st.caption("各注的第一區號碼互不重複。關閉後仍不會出現完全相同的兩注。")
    h6 = True
    if game.second_n:
        h6 = st.toggle("H6 第二區跨組不重複", key=init("w_h6", True))
        st.caption("各注的第二區號碼互不重複。")

    st.subheader("軟性條件")
    st.caption("14 項預設全部啟用。可逐項停用、鎖定或調整參數。")
    cards = {"S01": condition_card(game, "S01", loaded is not None)}
    previous_slot = st.container()
    for title, ids in GROUPS:
        with st.expander(title):
            for cid in ids:
                cards[cid] = condition_card(game, cid, loaded is not None)
    needed = [c for c in NEEDS_PREVIOUS if cards[c]["enabled"]]
    with previous_slot:
        previous = _previous_draw(game, needed, loaded)
    off = [condition_label(c) for c, v in cards.items() if not v["enabled"]]
    locked = [condition_label(c) for c, v in cards.items() if v["enabled"] and v["locked"]]
    st.caption(f"啟用 {len(cards) - len(off)} 項；停用：{'、'.join(off) or '無'}；"
               f"鎖定：{'、'.join(locked) or '無'}")
    waiting = [condition_label(c) for c in NEEDS_HISTORY if cards[c]["enabled"]]
    if waiting and loaded is None:
        st.caption(f"{NOT_ENABLED}：{'、'.join(waiting)}。")
    conditions = {cid: card if card["enabled"] else {"enabled": False}
                  for cid, card in cards.items()}
    pass_ratio.render(code, conditions, previous, loaded)

    order = order_view.render(cards, mode)
    profile_view.render(build_profile(code, mode, m, h4, h6, cards, order))
    seed = _seed()

    request: dict[str, Any] = {
        "game": code, "m": m, "mode": mode, "h4_disjoint": h4,
        "conditions": conditions, "previous_draw": previous, "relax_order": order,
    }
    if game.second_n:
        request["h6_second_disjoint"] = h6
    if loaded is not None:
        request["history"] = list(loaded.history)
    if seed is not None:
        request["seed"] = seed
    return request

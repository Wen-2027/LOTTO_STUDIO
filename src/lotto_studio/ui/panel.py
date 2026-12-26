"""Selection settings. Returns the SPEC 5.1 request dict; validation is the engine's job."""
from __future__ import annotations

from typing import Any, Mapping

import streamlit as st

from ..domain.conditions import CONDITION_IDS, default_conditions, param_bounds
from ..domain.games import GAMES, PICK, GameSpec
from ..domain.models import parse_request
from ..engine.context import data_gaps
from . import local_data, order_view, pass_ratio, profile_view
from .limits import DEFAULT_TICKETS, ticket_cap
from .messages import translate
from .profile import build_profile
from .texts import (CONDITIONS, GAME_NAMES, MODE_NAMES, NEEDS_HISTORY, NEEDS_PREVIOUS, NOT_ENABLED,
                    PARAM_NAMES, USER_INPUT, condition_label, ratio_name, segment_name)
from .widgets import corroborated_warning, init, window_input

CARD_WIDTH, FIELD_WIDTH = 270, 120  # pixels below which the grids drop a column


def _param_widget(game: GameSpec, cid: str, name: str, default: Any, disabled: bool) -> Any:
    prefix = f"w_{game.code}_{cid}_"
    label = PARAM_NAMES[cid, name]
    if cid == "S06" and name == "W":
        return window_input(label, prefix, default, disabled)
    if name == "big":
        key = init(prefix + name, list(default))
        chosen = st.pills(label, list(range(PICK + 1)), selection_mode="multi",
                          format_func=ratio_name, key=key, disabled=disabled, wrap=True)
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


def _freshness(game: GameSpec, latest: local_data.LocalData | None
               ) -> tuple[dict[str, Any] | None, tuple[str, ...]]:
    """(daily draw later than the history's end or None, draw days due and not stored).

    Both come from the health report, so this page and the health page cannot disagree.
    """
    if latest is None:
        return None, ()
    health = local_data.current_health(game.code)
    if health is None or health.problem:
        return None, ()
    draw = health.daily_draw
    newer = draw if draw and draw["period"] > latest.last_period else None
    return newer, health.overdue


def condition_card(game: GameSpec, cid: str, has_history: bool) -> tuple[dict[str, Any], Any]:
    """(all three fields, slot for the state line). Nothing is hidden while it is off."""
    default = default_conditions(game)[cid]
    with st.container(border=True, height="stretch", gap="xsmall"):
        with st.container(horizontal=True, horizontal_alignment="distribute",
                          vertical_alignment="center", gap="xsmall"):
            enabled = st.toggle(condition_label(cid),
                                key=init(f"w_{game.code}_{cid}_enabled", default.enabled))
            # S01 is never relaxed: its lock only decides what happens without a previous draw
            locked = st.checkbox(
                "鎖定", key=init(f"w_{game.code}_{cid}_locked", default.locked),
                disabled=not enabled,
                help=("缺上期號碼時停止選號。S01 只加權，不篩選，也不會被放寬。" if cid == "S01"
                      else "不放寬；缺資料時停止選號。"
                      if cid in NEEDS_HISTORY or cid in NEEDS_PREVIOUS else "不放寬。"))
        state = st.empty()
        st.caption(CONDITIONS[cid][1])
        if cid in NEEDS_HISTORY and not has_history:
            st.caption(f":orange[{NOT_ENABLED}。啟用時本次會暫停此條件；鎖定時則停止選號。]")
        fields = st.grid(2, min_column_width=FIELD_WIDTH, gap="xsmall",
                         vertical_alignment="bottom") if len(default.params) > 1 and cid != "S05" \
            else st.container(gap="xsmall")
        with fields:
            params = {name: _param_widget(game, cid, name, value, not enabled)
                      for name, value in default.params.items()}
    return {"enabled": enabled, "locked": locked, "params": params}, state


def _offer_daily(game: GameSpec, newer: Mapping[str, Any], manual: bool
                 ) -> dict[str, list[int]] | None:
    """A daily draw that does not continue the history is shown only (SPEC 8.5). It is the
    previous draw only while its switch is on and nothing was typed. No number of it enters
    the session state: each run takes it from the data at hand, so it goes with the data."""
    main = sorted(newer["main"])
    what = f"每日來源較新一期（期別 {newer['period']}，{newer['date']}）"
    st.caption(f"{what}：{'、'.join(map(str, main))}。取自發行機構每日結果頁，待年度檔核對，"
               "不會自動使用。")
    if not (len(set(main)) == PICK and 1 <= main[0] and main[-1] <= game.n):
        return None
    chosen = st.toggle("用這一期當上期", key=f"w_{game.code}_daily_{newer['period']}",
                       disabled=manual, help="手動欄有號碼時以手動號碼為準。")
    if manual or not chosen:
        return None
    st.caption(f"本次上期使用{what}。")
    return {"main": main}


def _previous_draw(game: GameSpec, latest: local_data.LocalData | None,
                   newer: Mapping[str, Any] | None, overdue: tuple[str, ...]
                   ) -> dict[str, list[int]] | None:
    numbers = st.multiselect(
        f"上期第一區號碼（{USER_INPUT}，6 個）", list(range(1, game.n + 1)),
        key=init(f"w_{game.code}_previous", []), max_selections=PICK,
        placeholder="請自行查詢後選入 6 個號碼")
    needed = [c for c in NEEDS_PREVIOUS if st.session_state.get(f"w_{game.code}_{c}_enabled", True)]
    if overdue:
        st.warning(f"缺期：{GAME_NAMES[game.code]}有 {len(overdue):,} 期應入庫而未入庫"
                   f"（最近一個缺的開獎日 {overdue[-1]}）。")
    daily = _offer_daily(game, newer, bool(numbers)) if newer else None
    if latest is not None and not numbers and not daily:
        st.caption(f"未輸入時，使用{local_data.label()}末期（期別 {latest.last_period}，"
                   f"{latest.last_date}）的號碼。")
        if overdue and overdue[-1] > latest.last_date:
            st.warning("上述末期不是最近一次開獎，請手動輸入"
                       + ("或改用每日來源那一期。" if newer else "。"))
    elif needed and len(numbers) != PICK and not daily:
        names = "、".join(condition_label(c) for c in needed)
        empty = ("清空時本次會暫停這些條件，鎖定時則停止選號。本工具不會代填號碼。"
                 if latest is None else f"清空時改用{local_data.label()}末期的號碼。")
        st.info(f"{names}需要上一期號碼（已選 {len(numbers)} 個，需剛好 6 個或全部清空）。{empty}")
    return {"main": sorted(numbers)} if numbers else daily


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


def _states(slots: Mapping[str, Any], cards: Mapping[str, Mapping[str, Any]],
            request: Mapping[str, Any]) -> None:
    """State line of every card. Checks the settings only: nothing is solved here."""
    gaps: dict[str, str] = {}
    try:
        gaps = data_gaps(parse_request(request))
    except (ValueError, TypeError, OverflowError) as exc:
        st.warning(f"目前設定不合法，產生號碼前需要修正：{translate(str(exc))}")
    for cid, card in cards.items():
        if not card["enabled"]:
            slots[cid].markdown(":gray-badge[停用]")
        elif cid in gaps and card["locked"]:
            slots[cid].markdown(":red-badge[資料不足：已鎖定，會停止選號]")
        elif cid in gaps:
            slots[cid].markdown(":orange-badge[資料不足：本次暫停]")
        elif cid == "S01":
            slots[cid].markdown(":blue-badge[只加權，不篩選]")
        else:
            slots[cid].markdown(":green-badge[啟用]" + (" :violet-badge[鎖定]" if card["locked"]
                                                      else ""))


def build_request() -> dict[str, Any]:
    with st.grid(2, min_column_width=CARD_WIDTH, gap="xsmall"):
        code = st.radio("彩種", list(GAMES), format_func=GAME_NAMES.__getitem__,
                        horizontal=True, key=init("w_game", "L"))
        mode = st.radio("模式", list(MODE_NAMES), format_func=MODE_NAMES.__getitem__,
                        horizontal=True, key=init("w_mode", "auto_relax"))
    game = GAMES[code]
    data = local_data.current(code)
    _data_status(data)
    loaded = data if data is not None and not data.problem else None
    grid = st.grid(2, min_column_width=CARD_WIDTH, gap="xsmall")
    with grid.cell():
        m = _tickets_input(game)
    with grid.cell():
        seed = _seed()
    st.caption("自動放寬：只有證明無解時，才依順序放寬未鎖定的條件並列出紀錄。嚴格：不更動任何條件。")
    previous = _previous_draw(game, loaded, *_freshness(game, loaded))

    st.subheader("硬性條件（永不放寬）")
    st.caption(f"固定套用：號碼在 1～{game.n}、每注 {PICK} 個且不重複"
               + (f"、第二區在 1～{game.second_n}。" if game.second_n else "。")
               + "鎖定的策略也視同硬性。")
    grid = st.grid(2, min_column_width=CARD_WIDTH, gap="xsmall")
    with grid.cell():
        h4 = st.toggle("H4 跨組零重疊", key=init("w_h4", True))
        st.caption("各注的第一區號碼互不重複。關閉後仍不會出現完全相同的兩注。")
    h6 = True
    if game.second_n:
        with grid.cell():
            h6 = st.toggle("H6 第二區跨組不重複", key=init("w_h6", True))
            st.caption("各注的第二區號碼互不重複。第二區為均勻抽樣，不受 14 項策略影響。")

    st.subheader("14 項策略")
    st.caption("預設全部啟用、全部未鎖定。鎖定：不放寬；缺資料時停止選號。")
    summary = st.container(gap="xsmall")
    cards: dict[str, dict[str, Any]] = {}
    slots: dict[str, Any] = {}
    with st.grid(2, min_column_width=CARD_WIDTH, gap="xsmall"):
        for cid in CONDITION_IDS:
            cards[cid], slots[cid] = condition_card(game, cid, loaded is not None)
    conditions = {cid: card if card["enabled"] else {"enabled": False}
                  for cid, card in cards.items()}
    pass_ratio.render(code, conditions, previous, loaded)
    order = order_view.render(cards, mode)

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

    off = [condition_label(c) for c, v in cards.items() if not v["enabled"]]
    locked = [condition_label(c) for c, v in cards.items() if v["enabled"] and v["locked"]]
    with summary:
        st.caption(f"啟用 {len(cards) - len(off)} 項；停用：{'、'.join(off) or '無'}；"
                   f"鎖定：{'、'.join(locked) or '無'}")
        waiting = [condition_label(c) for c in NEEDS_HISTORY if cards[c]["enabled"]]
        if waiting and loaded is None:
            st.caption(f"{NOT_ENABLED}：{'、'.join(waiting)}。")
        _states(slots, cards, request)
        st.button("恢復預設值", on_click=profile_view.reset, args=(code,),
                  help="還原這個彩種的 14 項策略、注數、模式、零重疊開關與放寬順序；"
                       "手動輸入的上期號碼與種子不變。")
    profile_view.render(build_profile(code, mode, m, h4, h6, cards, order))
    return request

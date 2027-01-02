"""Selection settings in three layers (SPEC 11, UI_UX): simple, advanced, settings page.

Returns the SPEC 5.1 request dict; validation is the engine's job. The request is read from
the session state, so a control the current layer does not draw keeps its value and stays
in effect.
"""
from __future__ import annotations

from dataclasses import replace
from contextlib import nullcontext
from typing import Any, Mapping, Sequence

import streamlit as st

from ..domain.conditions import (CONDITION_IDS, DEFAULT_RELAX_ORDER, S06_MAX_W, S06_MIN_W,
                                 Condition, default_conditions, param_bounds)
from ..domain.games import GAMES, PICK, GameSpec
from ..domain.models import parse_request
from ..engine.context import data_gaps
from . import local_data, order_view, pass_ratio, profile_view
from .limits import DEFAULT_TICKETS, ticket_cap
from .messages import translate
from .profile import build_profile
from .texts import (CONDITIONS, CUSTOM_WINDOW, GAME_NAMES, LAYER_NAMES, LOADING, LOADING_NOTICE,
                    MANUAL_NAMES, MODE_NAMES, NEEDS_HISTORY, NEEDS_PREVIOUS, NOT_ENABLED,
                    PARAM_NAMES, PRESET_NAMES, SCOPE_NAMES, USER_INPUT, condition_label,
                    older_segments_notice, ratio_name, segment_name)
from .widgets import capped_input, corroborated_warning, init, window_input

CARD_WIDTH, FIELD_WIDTH = 270, 120  # pixels below which the grids drop a column
SHAPE_PRESET = ("S02", "S03", "S04", "S05")
# request field -> suffix of its widget key
MANUAL_KEYS = {"include": "include", "exclude": "exclude",
               "include_second": "include2", "exclude_second": "exclude2"}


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
    with st.container(gap="xsmall"):  # one grid cell, with or without the note above
        return capped_input(label, label, low, high, key, disabled)


def _status_line(latest: local_data.LocalData, health: local_data.Health | None,
                 overdue: Sequence[str], drawn: Sequence[str] | None) -> tuple[str, bool]:
    """(the one line of the data box, whether it reports trouble). What must not be folded
    away (SPEC 8.2, 8.5) is here: data date, STALE, missing periods, the D-052 mark."""
    gaps = health is not None and bool(health.missing)  # in the period numbers: health page
    trouble = []
    if drawn is None:
        trouble.append("缺期無法確認")
    elif overdue:
        trouble.append(f"缺 {len(overdue):,} 期")
    if gaps:
        trouble.append("期別序號有缺")
    if latest.stale or overdue:
        trouble.append("資料過期（STALE）")
    if latest.newer_unverified:
        trouble.append("有較新期別未納入")
    if health is not None and health.unconfirmed:
        trouble.append("同步失敗")
    parts = [f"資料截止 {latest.last_date}（期別 {latest.last_period}）"]
    if drawn is not None and not overdue and not gaps:  # no "0 missing" beside a gap
        parts.append("缺 0 期")
    parts += [f":orange[{text}]" for text in trouble]
    if latest.corroborated_boundaries:
        parts.append("GAP_UNVERIFIED：含非官方核實接合")
    return "｜".join(parts), bool(trouble)


def _data_status(data: local_data.LocalData | None, health: local_data.Health | None,
                 overdue: Sequence[str], drawn: Sequence[str] | None) -> None:
    """One line with the details inside, then the source notes. Nothing at all when no
    private data is configured; data that cannot be loaded is never folded."""
    if data is None:
        return
    if data.problem:
        if local_data.loading():
            st.info(f"{LOADING_NOTICE}完成前依無資料狀態運作。")
        else:
            st.warning(f"{local_data.label()}未載入：{data.problem}依無資料狀態運作。")
        return
    years = data.corroborated_boundaries
    line, trouble = _status_line(data, health, overdue, drawn)
    icon = ":material/warning:" if trouble else ":material/info:"
    with st.expander(line, icon=icon, key="data_box"):
        st.info(f"{local_data.label()}：最新{segment_name(years)} {len(data.history):,} 期"
                f"（期別 {data.first_period}～{data.last_period}），資料截止 {data.last_date}。")
        corroborated_warning("本段歷史", years)
        if data.newer_unverified:
            st.warning("資料檔另有較新但未通過驗證的期別，未納入。")
        if data.stale:
            st.warning("資料最新一期距今超過 7 天。")
    if health is not None and len(health.segments) > 1:  # T-291: never folded
        st.warning(older_segments_notice(len(data.history),
                                         [s["rows"] for s in health.segments[:-1]]))
    if data.notes:  # SPEC 8.2: the joined boundaries and source notes are never folded
        st.caption("｜".join(data.notes))


def _freshness(latest: local_data.LocalData | None, health: local_data.Health | None
               ) -> tuple[dict[str, Any] | None, tuple[str, ...], tuple[str, ...] | None]:
    """(daily draw later than the history's end or None, draw days due and not stored,
    draw days already held and not stored; the last is None when that cannot be told).

    All come from the health report, so this page and the health page cannot disagree.
    """
    if latest is None:
        return None, (), ()
    if health is None or health.problem:
        return None, (), None
    draw = health.daily_draw
    newer = draw if draw and draw["period"] > latest.last_period else None
    return newer, health.overdue, health.drawn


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
            why = f":blue[{LOADING}。完成前" if local_data.loading() else f":orange[{NOT_ENABLED}。"
            st.caption(f"{why}啟用時本次會暫停此條件；鎖定時則停止選號。]")
        fields = st.grid(2, min_column_width=FIELD_WIDTH, gap="xsmall",
                         vertical_alignment="bottom") if len(default.params) > 1 and cid != "S05" \
            else st.container(gap="xsmall")
        with fields:
            params = {name: _param_widget(game, cid, name, value, not enabled)
                      for name, value in default.params.items()}
    return {"enabled": enabled, "locked": locked, "params": params}, state


def previous_basis(history_end: str, newer_date: str | None,
                   drawn: Sequence[str] | None) -> str:
    """Which draw may stand as the previous one when nothing is typed (ISO dates; L-A00
    8121516002, 8121775972): "daily" the newest daily draw, "history" the end of the
    history, or "none": a later draw has been held and is stored nowhere, or that cannot
    be told (``drawn`` is None), so no older draw is passed off."""
    if drawn is None:
        return "none"
    missing = drawn[-1] if drawn else ""
    if newer_date and newer_date > missing:
        return "daily"
    return "none" if newer_date or missing > history_end else "history"


def _six(game: GameSpec, draw: Mapping[str, Any]) -> list[int] | None:
    main = sorted(draw["main"])
    fit = len(main) == PICK and len(set(main)) == PICK and 1 <= main[0] and main[-1] <= game.n
    return main if fit else None


def _previous(game: GameSpec, latest: local_data.LocalData | None,
              newer: Mapping[str, Any] | None, drawn: Sequence[str] | None
              ) -> tuple[dict[str, list[int]] | None, str | None]:
    """(previous_draw, previous_from) of the request. No number of the data enters the
    session state: each run takes it from the data at hand, so it goes with the data."""
    if typed := st.session_state.get(f"w_{game.code}_previous", []):
        return {"main": sorted(typed)}, None
    if latest is None:
        return None, None
    numbers = _six(game, newer) if newer else None
    basis = ("none" if newer and not numbers
             else previous_basis(latest.last_date, newer and newer["date"], drawn))
    if basis == "daily":
        return {"main": numbers}, "daily"
    return None, "none" if basis == "none" else None


def _newest_text(game: GameSpec, newer: Mapping[str, Any]) -> str:
    numbers = "、".join(f"{n:02d}" for n in sorted(newer["main"]))
    extra = newer.get("extra")
    name = "第二區" if game.second_n else "特別號"
    return (f"最後已取得期別（每日來源，待年度檔核對）：期別 {newer['period']}（{newer['date']}）"
            f"　{'第一區' if game.second_n else '號碼'} {numbers}"
            + ("" if extra is None else f"　{name} {extra:02d}"))


def _previous_notes(game: GameSpec, latest: local_data.LocalData | None,
                    newer: Mapping[str, Any] | None, overdue: tuple[str, ...],
                    drawn: tuple[str, ...] | None, came_from: str | None) -> None:
    """The newest draw, what is used as the previous one and what is missing; every layer."""
    typed = st.session_state.get(f"w_{game.code}_previous", [])
    needed = [c for c in NEEDS_PREVIOUS if st.session_state.get(f"w_{game.code}_{c}_enabled", True)]
    if newer:
        st.info(_newest_text(game, newer))
    if overdue:
        st.warning(f"缺期：{GAME_NAMES[game.code]}有 {len(overdue):,} 期應入庫而未入庫"
                   f"（最近一個缺的開獎日 {overdue[-1]}）。")
    if latest is not None:
        held = newer["date"] if newer else latest.last_date
        if drawn is None:
            st.warning("資料狀態無法確認，無法判斷之後是否另有開獎。")
        elif pending := [day for day in drawn if day not in overdue and day > held]:
            st.warning(f"待新期更新：{pending[-1]} 已開獎（依排定開獎日），尚未取得；"
                       f"最後已取得的開獎日 {held}。")
        if drawn is None or newer or (drawn and drawn[-1] > latest.last_date):
            st.caption(f"歷史統計類條件（S06、S07、S13）截至 {latest.last_date}（該日為止，"
                       "不是目前的冷熱或遺漏）。")
    if len(typed) == PICK:  # fewer is not used: the message below asks for six
        st.caption(f"本次上期使用手動輸入的號碼（{USER_INPUT}；在「設定」頁修改或清空）。")
    if came_from == "daily":
        st.caption("本次上期使用上述每日來源的最近一期。")
    elif latest is not None and not typed:
        if came_from == "none":
            st.warning("上一期號碼目前無法確認。需要上期號碼的條件本次不執行"
                       "（鎖定時停止選號）；可到「設定」頁手動輸入。")
        else:
            st.caption(f"未輸入時，使用{local_data.label()}末期（期別 {latest.last_period}，"
                       f"{latest.last_date}）的號碼。")
    elif needed and len(typed) != PICK:
        names = "、".join(condition_label(c) for c in needed)
        empty = ("清空時本次會暫停這些條件，鎖定時則停止選號。本工具不會代填號碼。"
                 if latest is None else "清空時改由系統依資料判定上期。")
        if local_data.loading():
            empty = f"{LOADING}，完成後清空時改由系統依資料判定上期。"
        st.info(f"{names}需要上一期號碼（已選 {len(typed)} 個，需剛好 6 個或全部清空；"
                f"在「設定」頁輸入）。{empty}")


def _previous_input(game: GameSpec) -> None:
    st.multiselect(f"上期第一區號碼（{USER_INPUT}，6 個）", list(range(1, game.n + 1)),
                   key=init(f"w_{game.code}_previous", []), max_selections=PICK,
                   placeholder="請自行查詢後選入 6 個號碼")


def _seed_input() -> None:
    st.text_input("亂數種子（選填）", key=init("w_seed", ""), max_chars=10,
                  help="留空則自動產生。相同設定與種子會得到相同結果。")


def _seed() -> Any:
    text = st.session_state.get("w_seed", "").strip()
    if not text:
        return None
    # anything that is not a plain integer is passed on for the engine to reject
    return int(text) if text.isascii() and text.isdigit() else text


def _tickets_input(game: GameSpec) -> None:
    # the switches may not be drawn, but their values are in the session state
    h4 = st.session_state.get("w_h4", True)
    h6 = st.session_state.get("w_h6", True)
    cap = ticket_cap(game, h4, h6)
    key = init("w_m", DEFAULT_TICKETS)
    from . import device_store  # here: it imports this module
    with device_store.app_change() if st.session_state[key] > cap else nullcontext():
        capped_input("注數", f"注數（目前上限 {cap}）", 1, cap, key)


def _value(game: GameSpec, cid: str, name: str, default: Any) -> Any:
    """One parameter as its widget would report it, drawn in this run or not. A number
    typed outside the limits is held to them here too: the request is read before the widget."""
    prefix = f"w_{game.code}_{cid}_"
    if cid == "S06" and name == "W":
        choice = st.session_state.get(prefix + "Wsel", default)
        return choice if choice != CUSTOM_WINDOW else min(max(int(
            st.session_state.get(prefix + "Wcustom", default or 50)), S06_MIN_W), S06_MAX_W)
    value = st.session_state.get(prefix + name, default)
    if name in ("beta", "beta_prev"):
        return value
    if name == "big":
        return sorted(value)
    if name.endswith("range"):
        return list(value)
    low, high = param_bounds(game, cid)[name]
    return min(max(int(value), low), high)


def all_cards(game: GameSpec) -> dict[str, dict[str, Any]]:
    out = {}
    for cid, default in default_conditions(game).items():
        prefix = f"w_{game.code}_{cid}_"
        out[cid] = {"enabled": st.session_state.get(prefix + "enabled", default.enabled),
                    "locked": st.session_state.get(prefix + "locked", default.locked),
                    "params": {name: _value(game, cid, name, value)
                               for name, value in default.params.items()}}
    return out


def preset_conditions(game: GameSpec, preset: str) -> dict[str, Condition]:
    """A named strategy preset. None of them claims a better chance of winning."""
    defaults = default_conditions(game)
    if preset == "default":
        return dict(defaults)
    keep = SHAPE_PRESET if preset == "shape" else ()
    return {cid: replace(c, enabled=cid in keep, locked=False) for cid, c in defaults.items()}


def preset_of(game: GameSpec, cards: Mapping[str, Mapping[str, Any]]) -> str:
    for preset in ("default", "shape", "random"):
        if all(card == wanted.to_dict() if wanted.enabled else not card["enabled"]
               for card, wanted in ((cards[cid], w)
                                    for cid, w in preset_conditions(game, preset).items())):
            return preset
    return "custom"


def _apply_preset() -> None:
    preset, code = st.session_state["w_preset"], st.session_state.get("w_game", "L")
    if preset != "custom":
        profile_view.write_conditions(code, preset_conditions(GAMES[code], preset))


def tail_numbers(n: int, tails: Sequence[int]) -> list[int]:
    """First-zone numbers 1..n whose last digit is one of the tails."""
    wanted = set(tails)
    return [a for a in range(1, n + 1) if a % 10 in wanted]


def manual_numbers(game: GameSpec) -> dict[str, Any]:
    """The included / excluded numbers of the request; nothing when none is chosen."""
    out: dict[str, Any] = {}
    for field, suffix in MANUAL_KEYS.items():
        if field.endswith("second") and not game.second_n:
            continue
        numbers = set(st.session_state.get(f"w_{game.code}_{suffix}", []))
        if field == "exclude":  # an excluded tail is the same hard condition, spelled out
            numbers |= set(tail_numbers(game.n, st.session_state.get(f"w_{game.code}_tails", [])))
        if numbers:
            out[field] = sorted(numbers)
    scope = st.session_state.get("w_include_scope", "set")
    if scope != "set" and ("include" in out or "include_second" in out):
        out["include_scope"] = scope
    return out


def _manual_inputs(game: GameSpec) -> None:
    def pick(field: str, pool: int, placeholder: str) -> None:
        st.multiselect(MANUAL_NAMES[field], list(range(1, pool + 1)),
                       key=init(f"w_{game.code}_{MANUAL_KEYS[field]}", []),
                       placeholder=placeholder)

    pick("include", game.n, "不指定")
    pick("exclude", game.n, "不排除")
    if game.second_n:
        with st.expander("第二區指定", key="second_box"):
            pick("include_second", game.second_n, "不指定")
            pick("exclude_second", game.second_n, "不排除")


def read_request(game: GameSpec, loaded: local_data.LocalData | None,
                 previous: Mapping[str, Any] | None,
                 came_from: str | None = None) -> dict[str, Any]:
    request: dict[str, Any] = {
        "game": game.code, "m": int(st.session_state.get("w_m", DEFAULT_TICKETS)),
        "mode": st.session_state.get("w_mode", "auto_relax"),
        "h4_disjoint": st.session_state.get("w_h4", True),
        "conditions": {cid: card if card["enabled"] else {"enabled": False}
                       for cid, card in all_cards(game).items()},
        "previous_draw": previous, "relax_order": list(order_view.current_order()),
    }
    if game.second_n:
        request["h6_second_disjoint"] = st.session_state.get("w_h6", True)
    if came_from:
        request["previous_from"] = came_from
    if loaded is not None:
        request["history"] = list(loaded.history)
    if (seed := _seed()) is not None:
        request["seed"] = seed
    request.update(manual_numbers(game))
    return request


def _not_run(cards: Mapping[str, Mapping[str, Any]], gaps: Mapping[str, str]) -> str:
    """What the switches alone do not tell: conditions that are on but lack data."""
    short = "資料載入中" if local_data.loading() else "缺資料"
    if stopped := [cid for cid in gaps if cards[cid]["locked"]]:
        return f"{short}且鎖定：{'、'.join(stopped)}（會停止選號）"
    return f"{short}本次不執行：{'、'.join(gaps)}" if gaps else ""


SUMMARY_NUMBERS = 10  # the summary stays short; the controls hold the whole list


def _listed(numbers: Sequence[int]) -> str:
    text = "、".join(map(str, numbers[:SUMMARY_NUMBERS]))
    return text if len(numbers) <= SUMMARY_NUMBERS else f"{text}…等 {len(numbers)} 個"


def missing_note(request: Mapping[str, Any], gaps: Mapping[str, str]) -> str:
    """What missing data keeps from running, said next to the button; "" when nothing."""
    return _not_run(all_cards(GAMES[request["game"]]), gaps)


def summary(request: Mapping[str, Any], gaps: Mapping[str, str]) -> str:
    """The settings in effect, on the page; the button's bar links to them. Those kept on the settings page are
    named here too, so none acts unseen. `gaps` is the engine's answer (data_gaps)."""
    game = GAMES[request["game"]]
    cards = all_cards(game)
    preset = preset_of(game, cards)
    off = [cid for cid, card in cards.items() if not card["enabled"]]
    locked = [cid for cid, card in cards.items() if card["enabled"] and card["locked"]]
    parts = [GAME_NAMES[game.code], f"{request['m']} 注", MODE_NAMES[request["mode"]],
             f"{PRESET_NAMES[preset]}（策略開啟 {len(cards) - len(off)}／14）"]
    if note := _not_run(cards, gaps):
        parts.append(note)
    for field, short in (("include", "必選"), ("exclude", "排除"),
                         ("include_second", "二區必選"), ("exclude_second", "二區排除")):
        numbers = request.get(field)
        if field == "exclude":  # tails are named as such, not as the numbers they stand for
            if tails := st.session_state.get(f"w_{game.code}_tails"):
                parts.append(f"排除尾數 {'、'.join(map(str, sorted(tails)))}")
                numbers = sorted(st.session_state.get(f"w_{game.code}_exclude", []))
        if numbers:
            parts.append(f"{short} {_listed(numbers)}")
    if request.get("include_scope") == "each":
        parts.append("每注都含")
    if off and preset == "custom":      # a named preset already says which are off
        parts.append(f"停用 {'、'.join(off)}")
    if locked:
        parts.append(f"鎖定 {'、'.join(locked)}")
    if not request["h4_disjoint"]:
        parts.append("H4 關")
    if request.get("h6_second_disjoint") is False:
        parts.append("H6 關")
    if st.session_state.get(f"w_{game.code}_previous"):
        parts.append("上期：手動")
    elif came_from := request.get("previous_from"):
        parts.append("上期：每日來源" if came_from == "daily" else "上期：無法確認")
    if "seed" in request:
        parts.append(f"種子 {request['seed']}")
    if request["relax_order"] != list(DEFAULT_RELAX_ORDER):
        parts.append("放寬順序：自訂")
    return "｜".join(parts)


def _gaps(request: Mapping[str, Any]) -> dict[str, str]:
    """Checks the settings only: nothing is solved here."""
    try:
        return data_gaps(parse_request(request))
    except (ValueError, TypeError, OverflowError) as exc:
        st.warning(f"目前設定不合法，產生號碼前需要修正：{translate(str(exc))}")
    return {}


def _states(slots: Mapping[str, Any], cards: Mapping[str, Mapping[str, Any]],
            gaps: Mapping[str, str]) -> None:
    """State line of every card."""
    loading = local_data.loading()
    for cid, card in cards.items():
        if not card["enabled"]:
            slots[cid].markdown(":gray-badge[停用]")
        elif cid in gaps and loading:
            slots[cid].markdown(":blue-badge[載入中：已鎖定，現在產生會停止選號]" if card["locked"]
                                else ":blue-badge[載入中：現在產生會暫停]")
        elif cid in gaps and card["locked"]:
            slots[cid].markdown(":red-badge[資料不足：已鎖定，會停止選號]")
        elif cid in gaps:
            slots[cid].markdown(":orange-badge[資料不足：本次暫停]")
        elif cid == "S01":
            slots[cid].markdown(":blue-badge[只加權，不篩選]")
        else:
            slots[cid].markdown(":green-badge[啟用]" + (" :violet-badge[鎖定]" if card["locked"]
                                                      else ""))


def _advanced(game: GameSpec) -> None:
    """Switches of the advanced layer that the request depends on."""
    st.radio("模式", list(MODE_NAMES), format_func=MODE_NAMES.__getitem__, horizontal=True,
             key=init("w_mode", "auto_relax"))
    st.caption("自動放寬：只有證明無解時，才依順序放寬未鎖定的條件並列出紀錄。嚴格：不更動任何條件。")
    st.multiselect("排除尾數", list(range(10)), key=init(f"w_{game.code}_tails", []),
                   placeholder="不排除")
    st.caption("尾數指號碼的個位數；等同把該尾數的號碼全部加入排除號（只作用於第一區）。"
               "設定檔存的是展開後的號碼。")
    st.radio("必選號範圍", list(SCOPE_NAMES), format_func=SCOPE_NAMES.__getitem__,
             horizontal=True, key=init("w_include_scope", "set"))
    st.caption(f"固定套用（硬性條件，永不放寬）：號碼在 1～{game.n}、每注 {PICK} 個且不重複"
               + (f"、第二區在 1～{game.second_n}" if game.second_n else "")
               + "、必選與排除號。鎖定的策略也視同硬性。")
    grid = st.grid(2, min_column_width=CARD_WIDTH, gap="xsmall")
    with grid.cell():
        st.toggle("H4 跨組零重疊", key=init("w_h4", True))
        st.caption("各注的第一區號碼互不重複。關閉後仍不會出現完全相同的兩注。")
    if game.second_n:
        with grid.cell():
            st.toggle("H6 第二區跨組不重複", key=init("w_h6", True))
            st.caption("各注的第二區號碼互不重複。第二區為均勻抽樣，不受 14 項策略影響。")


def _strategies(game: GameSpec, request: Mapping[str, Any],
                loaded: local_data.LocalData | None, gaps: Mapping[str, str]) -> None:
    on = sum(c["enabled"] for c in request["conditions"].values())
    with st.expander(f"14 項策略（啟用 {on}）", key="strategy_box"):
        st.caption("預設全部啟用、全部未鎖定。鎖定：不放寬；缺資料時停止選號。")
        note = st.container(gap="xsmall")
        cards: dict[str, dict[str, Any]] = {}
        slots: dict[str, Any] = {}
        with st.grid(2, min_column_width=CARD_WIDTH, gap="xsmall"):
            for cid in CONDITION_IDS:
                cards[cid], slots[cid] = condition_card(game, cid, loaded is not None)
    off = [condition_label(c) for c, v in cards.items() if not v["enabled"]]
    locked = [condition_label(c) for c, v in cards.items() if v["enabled"] and v["locked"]]
    with note:
        st.caption(f"啟用 {len(cards) - len(off)} 項；停用：{'、'.join(off) or '無'}；"
                   f"鎖定：{'、'.join(locked) or '無'}")
        waiting = [condition_label(c) for c in NEEDS_HISTORY if cards[c]["enabled"]]
        if waiting and loaded is None:
            why = LOADING if local_data.loading() else NOT_ENABLED
            st.caption(f"{why}：{'、'.join(waiting)}。")
        _states(slots, cards, gaps)


def build_request() -> tuple[dict[str, Any], dict[str, str]]:
    """The selection page's settings (at most 8 main controls in the simple layer) and
    the conditions that cannot be evaluated with the data at hand."""
    layer = st.segmented_control("介面模式", list(LAYER_NAMES), format_func=LAYER_NAMES.__getitem__,
                                 required=True, key=init("w_layer", "simple"))
    code = st.radio("彩種", list(GAMES), format_func=GAME_NAMES.__getitem__,
                    horizontal=True, key=init("w_game", "L"))
    game = GAMES[code]
    data = local_data.current(code)
    loaded = data if data is not None and not data.problem else None
    health = None if loaded is None else local_data.current_health(code)
    newer, overdue, drawn = _freshness(loaded, health)
    _data_status(data, health, overdue, drawn)
    _tickets_input(game)
    st.session_state["w_preset"] = preset_of(game, all_cards(game))  # shows what is in effect
    st.selectbox("策略預設", list(PRESET_NAMES), format_func=PRESET_NAMES.__getitem__,
                 key="w_preset", on_change=_apply_preset,
                 help="原始預設：14 項全開。形狀均衡：只開 S02～S05。純隨機：策略全停。"
                      "任一種都不影響單注中獎機率。")
    _manual_inputs(game)
    if layer == "advanced":
        _advanced(game)
    previous, came_from = _previous(game, loaded, newer, drawn)
    _previous_notes(game, loaded, newer, overdue, drawn, came_from)
    request = read_request(game, loaded, previous, came_from)
    gaps = _gaps(request)          # outside any fold: an invalid setting is always visible
    tails = st.session_state.get(f"w_{code}_tails", [])
    if both := sorted(set(request.get("include", ())) & set(tail_numbers(game.n, tails))):
        st.warning(f"必選號 {'、'.join(map(str, both))} 的尾數在「排除尾數」中："
                   "請移除這些必選號，或取消該尾數。")
    if layer == "advanced":
        _strategies(game, request, loaded, gaps)
        with st.expander("通過組合比例", key="ratio_box"):
            pass_ratio.render(code, request["conditions"], previous, loaded,
                              {**manual_numbers(game),
                               **({"previous_from": came_from} if came_from else {})})
    return request, gaps


def render_settings() -> None:
    """Expert functions, for the game chosen on the selection page."""
    st.header("設定")
    code = st.session_state.get("w_game", "L")
    game = GAMES[code]
    st.caption(f"套用於{GAME_NAMES[code]}（在策略選號頁切換彩種）。")
    _seed_input()
    _previous_input(game)
    mode = st.session_state.get("w_mode", "auto_relax")
    order = order_view.render(all_cards(game), mode)
    st.button("恢復預設值", on_click=profile_view.reset, args=(code,),
              help="還原這個彩種的 14 項策略、注數、模式、零重疊開關、放寬順序與必選／排除號；"
                   "手動輸入的上期號碼與種子不變。")
    h4, h6 = st.session_state.get("w_h4", True), st.session_state.get("w_h6", True)
    m = min(max(int(st.session_state.get("w_m", DEFAULT_TICKETS)), 1), ticket_cap(game, h4, h6))
    profile_view.render(build_profile(code, mode, m, h4, h6 if game.second_n else True,
                                      all_cards(game), order, manual_numbers(game)))

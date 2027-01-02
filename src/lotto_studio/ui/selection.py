"""Selection page: settings on the left, the last result and its analysis on the right.

Only the button calls the engine. Its answer is kept with the exact request that made it,
so a changed setting can neither recompute it nor pass as its origin.
"""
from __future__ import annotations

import time
from typing import Any, Mapping

import streamlit as st

from ..engine import generate
from . import local_data, records_view, results
from .analysis import analyse
from .attribution import attribution_line
from .pages import research_enabled
from .panel import build_request, missing_note, summary
from .records import from_result
from .texts import GAME_NAMES, MANUAL_NAMES, condition_label

# anchors used by the action bar
RESULT, SETTINGS, IN_EFFECT = "result", "settings", "in-effect"
_SETTING_NAMES = {"game": "彩種", "m": "注數", "mode": "模式", "h4_disjoint": "H4 跨組零重疊",
                  "h6_second_disjoint": "H6 第二區跨組不重複", "previous_draw": "上期號碼",
                  "previous_from": "上期判定",
                  "relax_order": "放寬順序", "seed": "亂數種子", "history": "歷史資料",
                  "include_scope": "必選號範圍", **MANUAL_NAMES}


def _save(rows: list) -> None:
    kept = records_view.add(rows)
    st.session_state["save_report"] = (kept, len(rows) - kept)
    if kept:  # none kept: the button stays, for after the records are cleared (T-204)
        st.session_state["saved_result"] = True


def changed_settings(used: Mapping[str, Any], now: Mapping[str, Any]) -> list[str]:
    """Names of what differs between two requests of one game."""
    names = [name for key, name in _SETTING_NAMES.items() if used.get(key) != now.get(key)]
    before, after = used.get("conditions", {}), now["conditions"]
    return names + [condition_label(c) for c in after if before.get(c) != after[c]]


def _run(request: dict[str, Any], plan: Any = None) -> None:
    # T-246: said with the result for as long as it is kept, also after the data arrived
    st.session_state["result_while_loading"] = local_data.loading()
    started = time.perf_counter()
    research = None  # what became of the research plan (T-187); it never enters the request
    if plan is None:
        response = generate(request)
    else:
        from . import next_exclusion
        response, research = next_exclusion.solve(request, plan)
    seconds = time.perf_counter() - started
    st.session_state["last_result"] = (request, response, seconds, analyse(request, response),
                                       research)
    from . import backtest_view  # on first use: not paid for at cold start (T-96)
    backtest_view.remember_settings(request)
    st.session_state.pop("saved_result", None)
    st.session_state.pop("save_report", None)


def _links(state: str) -> str:
    # en spaces: with wider ones the three links took two rows at 360px
    return f"[{state}](#{RESULT})\u2002[回設定](#{SETTINGS})\u2002[生效設定](#{IN_EFFECT})"


def _bar(note: str) -> tuple[bool, Any]:
    """st.bottom keeps the button in reach on every screen; the links jump within the page.
    T-35: it is fixed over the page, so it holds only the button, the links and `note`, what
    missing data keeps from running; the settings in effect are read on the page."""
    with st.bottom.container(gap="xxsmall"):
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            clicked = st.button("產生號碼", type="primary", size="large", width=132)
            status = st.container(width="stretch").empty()
        if note:
            st.markdown(note)
    return clicked, status


def render() -> None:
    left, right = st.columns([11, 10], gap="medium")
    with left:
        st.header("選號設定", anchor=SETTINGS)
        request, gaps = build_request()
        plan = None
        if research_enabled():
            from . import next_exclusion  # on first use: not paid for at cold start (T-96)
            plan = next_exclusion.section(request)
        st.subheader("目前生效設定", anchor=IN_EFFECT)
        st.markdown(summary(request, gaps) + (f"｜{plan.note}" if plan else ""))
    clicked, status = _bar(missing_note(request, gaps))
    with right:
        st.header("選號結果", anchor=RESULT)
        if clicked:
            with st.spinner("計算中……"):
                _run(request, plan)
        _result(request, status, plan)
        st.divider()
        records_view.render()
    attribution_line(request["game"])


def _result(request: dict[str, Any], status: Any, plan: Any = None) -> None:
    """Draws the kept result. One of the other game is not drawn (T-121: it reads as this
    game's) but stays in the session, so switching back shows it again."""
    last = st.session_state.get("last_result")
    if last and last[0]["game"] == request["game"]:
        used, response, seconds, found, research = last
        changes = changed_settings(used, request)
        if (research.plan if research else None) != plan:
            changes.append("研究排除")
        outdated = used != request or "研究排除" in changes
        if outdated:
            st.warning("**依先前設定**　設定已變更；下面是上一次產生的結果，不是目前設定的結果。"
                       "要套用新設定請再按一次「產生號碼」。\n\n"
                       f"已變更：{'、'.join(changes)}")
        old = "（依先前設定）" if outdated else ""
        loading = st.session_state.get("result_while_loading", False)
        status.markdown(_links(f"結果：{results.status_name(response, loading)} "
                               f"{results.count_line(response)}{old}"))
        if research:
            from . import next_exclusion
            next_exclusion.of_result(research)
        results.render(used, response, seconds, found, outdated=outdated, loading=loading)
        if response.tickets:
            rows = from_result(used, response)
            if research:  # kept apart from the settings, where only hand-typed numbers are
                rows = [{**row, "research": research.saved()} for row in rows]
            st.button("存入我的紀錄", on_click=_save, args=(rows,),
                      disabled=st.session_state.get("saved_result", False))
            if response.status.value == "PARTIAL":
                st.caption(f"這是部分結果：只會存入這 {len(rows)} 注，"
                           f"不是要求的 {response.requested} 注。")
            if report := st.session_state.get("save_report"):
                kept, left_out = report
                if left_out:
                    st.warning(f"已存入 {kept} 筆，{left_out} 筆未存入：本工作階段最多保存 "
                               f"{records_view.MAX_ROWS} 筆。需要保存請先下載，清除紀錄後再存。")
                else:
                    st.success(f"已存入 {kept} 筆。")
    else:
        st.write("尚未產生。調整設定不會自動計算，按「產生號碼」才會計算。")
        if last:
            other = GAME_NAMES[last[0]["game"]]
            st.caption(f"{other}的上一次結果已收起，切回{other}即可再看；"
                       "在這裡按「產生號碼」會取代它。「我的紀錄」不受影響。")
        status.markdown(_links("尚未產生結果"))

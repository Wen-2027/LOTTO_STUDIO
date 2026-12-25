"""Render an engine response. Numbers are shown only for FEASIBLE and PARTIAL."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

import streamlit as st

from ..domain.models import RelaxationEntry, Response, Suspension
from .messages import (STATUS_NAMES, relax_reason, shortfall, suggestions, time_limited,
                       translate)
from .texts import (BUSY_NOTE, GAME_NAMES, MODE_NAMES, USER_INPUT, condition_label,
                    format_condition)


def _changed(entry: RelaxationEntry) -> tuple[str, str]:
    """Old and new value, limited to the parameters that moved."""
    before, after = entry.before, entry.after
    if before["enabled"] and after["enabled"]:
        keys = [k for k in after["params"] if before["params"][k] != after["params"][k]]
        before = {**before, "params": {k: before["params"][k] for k in keys}}
        after = {**after, "params": {k: after["params"][k] for k in keys}}
    return format_condition(entry.condition, before), format_condition(entry.condition, after)


def _relaxation_log(response: Response) -> None:
    if not response.relaxation_log:
        return
    st.warning(f"已自動放寬 {len(response.relaxation_log)} 步。以下是放寬紀錄：")
    # many steps share one proof: each explanation is written once and referred to by number
    reasons: dict[str, int] = {}
    rows = []
    for entry in response.relaxation_log:
        before, after = _changed(entry)
        action, why = relax_reason(entry.reason)
        if why:
            action += f"（原因 {reasons.setdefault(why, len(reasons) + 1)}）"
        rows.append({"條件": condition_label(entry.condition), "原值": before, "新值": after,
                     "處置": action})
    st.markdown("\n".join(f"- 原因 {n}：{why}" for why, n in reasons.items()))
    st.table(rows)


def _shortfall(response: Response) -> None:
    if response.status.value != "PARTIAL":
        return
    causes, verdict = shortfall(response.shortfall_reason or "")
    st.warning(f"部分結果：要求 {response.requested} 注，實際 {len(response.tickets)} 注。\n\n"
               + "\n".join(f"- {c}" for c in causes) + (f"\n\n{verdict}" if verdict else ""))


def suspended_table(suspended: Sequence[Suspension]) -> None:
    """Conditions left out for lack of data: not a relaxation, so listed separately."""
    if not suspended:
        return
    st.markdown("**暫停的條件（資料不足，不是放寬）**")
    st.table([{"條件": condition_label(s.condition), "缺少的資料": translate(s.reason)}
              for s in suspended])


def _tickets(response: Response) -> None:
    for index, ticket in enumerate(response.tickets, 1):
        numbers = " ".join(f"`{x:02d}`" for x in ticket.main)
        second = "" if ticket.second is None else f"　第二區 `{ticket.second:02d}`"
        st.markdown(f"**第 {index} 注**　{numbers}{second}")


def _applied(request: Mapping[str, Any], response: Response) -> None:
    st.markdown("**實際套用條件**")
    lines = [f"- H4 跨組零重疊：{'開' if request['h4_disjoint'] else '關'}"]
    if "h6_second_disjoint" in request:
        lines.append(f"- H6 第二區跨組不重複：{'開' if request['h6_second_disjoint'] else '關'}")
    for cid, condition in response.applied_conditions.items():
        if condition.enabled:
            lock = "（鎖定）" if condition.locked else ""
            lines.append(f"- {condition_label(cid)}{lock}：{format_condition(cid, condition.to_dict())}")
    st.markdown("\n".join(lines))


def _pass_counts(response: Response) -> None:
    counts = response.diagnostics.pass_count_by_condition
    if not counts:
        return
    with st.expander("各條件單獨通過的組合數"):
        for cid, count in counts.items():
            st.markdown(f"- {condition_label(cid)}：{count:,} 組")
        if response.diagnostics.feasible_count is not None:
            st.markdown(f"同時通過全部條件：{response.diagnostics.feasible_count:,} 組")


def render(request: Mapping[str, Any], response: Response) -> None:
    status = response.status.value
    title = f"{GAME_NAMES[request['game']]}｜{MODE_NAMES[request['mode']]}模式｜{STATUS_NAMES[status]}（{status}）"
    st.subheader("結果")
    # shortfall, suspensions and the relaxation log always precede the numbers, never collapsed
    _shortfall(response)
    if time_limited(response):
        st.info(BUSY_NOTE)
    suspended_table(response.suspended)
    _relaxation_log(response)
    if status in ("FEASIBLE", "PARTIAL"):
        (st.success if status == "FEASIBLE" else st.warning)(title)
        _tickets(response)
        _applied(request, response)
        source = {"user": USER_INPUT, "history": "歷史資料"}.get(response.previous_source or "")
        st.caption(f"亂數種子：{response.seed}"
                   + (f"　上期號碼來源：{source}" if source else "")
                   + f"　版本：{response.rng_version}")
    else:
        st.error(title)
        reasons = [translate(m) for m in response.diagnostics.messages] or ["引擎未提供原因。"]
        st.markdown("**原因**\n" + "\n".join(f"- {r}" for r in reasons))
        tips = suggestions(response)
        if status == "INFEASIBLE" and request["mode"] == "strict":
            tips = tips + ["或改用「自動放寬」模式（只放寬未鎖定的軟性條件）。"]
        st.markdown("**可以調整**\n" + "\n".join(f"- {t}" for t in tips))
    _pass_counts(response)

"""Render an engine response. Numbers are shown only for FEASIBLE and PARTIAL."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

import streamlit as st

from ..domain.models import RelaxationEntry, Response, Suspension
from . import analysis, charts
from .messages import (STATUS_NAMES, relax_reason, shortfall, suggestions, time_limited,
                       translate)
from ..domain.games import GAMES
from .texts import (BUSY_NOTE, GAME_NAMES, LOADING, MANUAL_NAMES, MODE_NAMES, SCOPE_NAMES,
                    USER_INPUT, condition_label, format_condition)


NOT_AVAILABLE = "未取得"
SHOWN_PAIRS = 10
SHOWN_VALUES = 10    # per-ticket values in one cell of the check table
TIMED_OUT = ("**逾時**：本次到達時間上限，搜尋沒有做完。這不是完整結果，"
             "也不代表湊不出要求的注數。")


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
    st.table(rows, hide_index=True)


def _shortfall(response: Response) -> None:
    if time_limited(response):
        st.warning(TIMED_OUT)
    if response.status.value != "PARTIAL":
        return
    causes, verdict = shortfall(response.shortfall_reason or "")
    made = len(response.tickets)
    st.warning(f"部分結果：要求 {response.requested} 注，實際 {made} 注。"
               f"**不是完整結果**，還差 {response.requested - made} 注。\n\n"
               + "\n".join(f"- {c}" for c in causes) + (f"\n\n{verdict}" if verdict else ""))


def count_line(response: Response) -> str:
    """The count for a one-line status: a shortfall and a timeout are never left out."""
    made = len(response.tickets)
    of = f"／{response.requested}" if response.status.value == "PARTIAL" else ""
    return f"{made}{of} 注" + ("（逾時）" if time_limited(response) else "")


def status_name(response: Response, loading: bool = False) -> str:
    """T-246: data still on its way is not said to be lacking."""
    if loading and response.status.value == "DATA_UNAVAILABLE":
        return LOADING
    return STATUS_NAMES[response.status.value]


def _awaited(reason: str) -> str:
    """The engine's reason for a gap, worded for a result made while the data was loading."""
    what = "上期號碼" if reason.startswith("previous draw missing") else "歷史資料"
    return f"{LOADING}，產生時尚未取得{what}。"


def suspended_table(suspended: Sequence[Suspension], loading: bool = False) -> None:
    """Conditions left out for lack of data: not a relaxation, so listed separately."""
    if not suspended:
        return
    why, column, reason = (LOADING, "尚未取得的資料", _awaited) if loading else (
        "資料不足", "缺少的資料", translate)
    st.markdown(f"**暫停的條件（{why}，不是放寬）**")
    st.table([{"條件": condition_label(s.condition), column: reason(s.reason)}
              for s in suspended], hide_index=True)


def _comparison(request: Mapping[str, Any], response: Response) -> None:
    """Net effect of the relaxation: requested against applied, one row per condition."""
    if not response.relaxation_log:
        return
    first: dict[str, RelaxationEntry] = {}
    steps: dict[str, int] = {}
    for entry in response.relaxation_log:
        first.setdefault(entry.condition, entry)
        steps[entry.condition] = steps.get(entry.condition, 0) + 1
    st.markdown("**放寬前後對照**")
    st.table([{"策略": condition_label(cid),
               "放寬前": format_condition(cid, entry.before),
               "放寬後": format_condition(cid, response.applied_conditions[cid].to_dict()),
               "步數": str(steps[cid])} for cid, entry in first.items()], hide_index=True)


def _tickets(response: Response, found: analysis.Analysis) -> None:
    checked = [c.passed for c in found.checks if c.passed is not None]
    for index, ticket in enumerate(response.tickets, 1):
        numbers = " ".join(f"`{x:02d}`" for x in ticket.main)
        second = "" if ticket.second is None else f"　第二區 `{ticket.second:02d}`"
        met = sum(passed[index - 1] for passed in checked)
        mark = ":green[✓" if met == len(checked) else ":red[✗"
        st.markdown(f"**第 {index} 注**　{numbers}{second}　{mark} 符合 {met}／{len(checked)}]")


def _setting(check: analysis.Check) -> str:
    final = format_condition(check.condition, check.final.to_dict())
    if check.state == analysis.RELAXED:
        before = format_condition(check.condition, check.requested.to_dict())
        return f"{before} → 放寬為 {final}"
    if check.state == analysis.RELAXED_OFF:
        before = format_condition(check.condition, check.requested.to_dict())
        return f"{before} → 停用"
    if check.state == analysis.SUSPENDED:
        return format_condition(check.condition, check.requested.to_dict())
    return final


def _numbered(values: Sequence[str]) -> str:
    """①.. for each ticket, so that a value is never matched to the wrong one."""
    starts = ((1, 0x2460), (21, 0x3251), (36, 0x32B1))  # circled 1-20, 21-35, 36-50
    marks = [chr(code + i - first) for i in range(1, len(values) + 1)
             for first, code in [max(s for s in starts if s[0] <= i)]]
    return " ".join(f"{mark}\u2060{value}" for mark, value in zip(marks, values))


def _actual(values: Sequence[str] | None) -> str:
    """One cell of the check table: past SHOWN_VALUES tickets it says how many there are."""
    if values is None:
        return NOT_AVAILABLE
    more = f" …（共 {len(values)} 注）" if len(values) > SHOWN_VALUES else ""
    return _numbered(values[:SHOWN_VALUES]) + more


def _verdict(check: analysis.Check, loading: bool = False) -> str:
    if check.passed is not None:
        met, total = sum(check.passed), len(check.passed)
        return f"{'✓' if met == total else '✗'} {met}／{total}"
    return {analysis.WEIGHT: "— 只加權", analysis.OFF: "— 停用",
            analysis.RELAXED_OFF: "△ 放寬後停用",
            analysis.SUSPENDED: f"— 暫停（{'資料載入中' if loading else '缺資料'}）"}[check.state]


def _applied(request: Mapping[str, Any], response: Response, found: analysis.Analysis,
             loading: bool) -> None:
    st.markdown("**條件驗證：設定值與實際值**")
    lines = [f"- H4 跨組零重疊：{'開' if request['h4_disjoint'] else '關'}"]
    if "h6_second_disjoint" in request:
        lines.append(f"- H6 第二區跨組不重複：{'開' if request['h6_second_disjoint'] else '關'}")
    for field, name in MANUAL_NAMES.items():
        if numbers := request.get(field):
            scope = (f"（{SCOPE_NAMES[request.get('include_scope', 'set')]}）"
                     if field.startswith("include") else "")
            lines.append(f"- {name}{scope}：{'、'.join(map(str, numbers))}")
    st.markdown("\n".join(lines))
    st.table([{"策略": condition_label(c.condition) + ("（鎖定）" if c.final.locked else ""),
               "設定值": _setting(c),
               "實際值（①＝第 1 注）": _actual(c.actual),
               "符合": _verdict(c, loading)} for c in found.checks], hide_index=True)
    if len(response.tickets) > SHOWN_VALUES:
        st.caption(f"「實際值」只列前 {SHOWN_VALUES} 注，其餘各注請在下方「逐注解釋」選注查看；"
                   "「符合」仍計全部注數。")
    st.caption("「符合」採引擎自己的判定式；引擎回傳前另已獨立複核全部條件。")


def _explain(request: Mapping[str, Any], response: Response, found: analysis.Analysis,
             loading: bool) -> None:
    """One ticket at a time: the checks of the table below, read down instead of across."""
    with st.expander("逐注解釋"):
        # no key: another number of tickets is another widget, so it starts at the first one
        index = st.selectbox("查看哪一注", range(len(response.tickets)),
                             format_func=lambda i: f"第 {i + 1} 注")
        ticket = response.tickets[index]
        held = []
        if main := [x for x in ticket.main if x in request.get("include", ())]:
            held.append("必選號 " + "、".join(map(str, main)))
        if ticket.second is not None and ticket.second in request.get("include_second", ()):
            held.append(f"第二區必選號 {ticket.second}")
        if request.get("include") or request.get("include_second"):
            st.markdown(f"本注含：{'；'.join(held) or '沒有必選號'}")
        lines = []
        for c in found.checks:
            if c.state == analysis.OFF:
                continue
            value = NOT_AVAILABLE if c.actual is None else c.actual[index]
            mark = _verdict(c, loading) if c.passed is None else "✓" if c.passed[index] else "✗"
            lines.append(f"- {condition_label(c.condition)}：本注 {value}　{mark}　"
                         f"（設定：{_setting(c)}）")
        st.markdown("\n".join(lines))


def _coverage(request: Mapping[str, Any], response: Response, found: analysis.Analysis) -> None:
    cover, game = found.coverage, GAMES[request["game"]]
    st.markdown("**號碼覆蓋與跨注重疊**")
    overlap = cover.pairs[0][0] if cover.pairs else 0
    with st.grid(4, min_column_width=130, gap="xsmall"):
        st.metric("覆蓋號碼", f"{cover.covered}／{game.n}")
        st.metric("覆蓋率", f"{cover.covered / game.n:.1%}")
        st.metric("重複使用的號碼", f"{cover.repeated} 個")
        st.metric("兩注最多重疊", f"{overlap} 個")
        if game.second_n:
            st.metric("第二區覆蓋", f"{len(cover.second)}／{game.second_n}")
    single = max(cover.counts.values()) <= 1 and len(response.tickets) <= len(charts.SERIES)
    top = max(cover.counts.values())
    cells = {}
    for x, owners in cover.owners.items():
        who = "、".join(f"第 {i} 注" for i in owners) or "未選"
        if not owners:
            fill, ink, note = charts.EMPTY, charts.INK_SOFT, "·"
        elif single:
            fill, ink, note = charts.SERIES[owners[0] - 1], charts.INK_DARK, f"注{owners[0]}"
        else:
            (fill, ink), note = charts.ramp(len(owners), 1, top), f"{len(owners)}次"
        cells[x] = {"fill": fill, "ink": ink, "note": note, "號碼": f"{x:02d}", "使用": who}
    charts.board(cells, ("號碼", "使用"), "號碼覆蓋矩陣")
    st.caption(("每種顏色是一注，格內「注 1」等文字標明是哪一注" if single
                else "顏色越亮代表越多注用到，格內文字是使用次數")
               + "；「·」是沒有選到的號碼。覆蓋多寡不影響單注中獎機率。")
    if overlap:
        most = [p for p in cover.pairs if p[0] == overlap]
        st.caption(f"重疊最多的注組（{overlap} 個相同）："
                   + "、".join(f"第 {i}＋{j} 注" for _, i, j in most[:SHOWN_PAIRS])
                   + (f"等 {len(most)} 組" if len(most) > SHOWN_PAIRS else "") + "。")


def _run_facts(response: Response, seconds: float | None) -> None:
    diagnostics = response.diagnostics
    with st.grid(4, min_column_width=130, gap="xsmall"):
        st.metric("注數（實際／要求）", f"{len(response.tickets)}／{response.requested or '未取得'}")
        st.metric("求解時間", NOT_AVAILABLE if seconds is None else f"{seconds:.2f} 秒",
                  help="從送出到取得結果的時間，含等候其他請求。")
        st.metric("搜尋節點", f"{diagnostics.nodes:,}", help="引擎回報的累計節點數。")
        st.metric("可行組合數", NOT_AVAILABLE if diagnostics.feasible_count is None
                  else f"{diagnostics.feasible_count:,}",
                  help="同時通過全部套用條件的第一區組合數；已由證明得知無解時不計算。")


def _pass_counts(response: Response) -> None:
    counts = response.diagnostics.pass_count_by_condition
    if not counts:
        return
    with st.expander("各條件單獨通過的組合數"):
        for cid, count in counts.items():
            st.markdown(f"- {condition_label(cid)}：{count:,} 組")
        if response.diagnostics.feasible_count is not None:
            st.markdown(f"同時通過全部條件：{response.diagnostics.feasible_count:,} 組")


def render(request: Mapping[str, Any], response: Response, seconds: float | None = None,
           found: analysis.Analysis | None = None, *, outdated: bool = False,
           loading: bool = False) -> None:
    """`loading`: the request was made while the draw data was still on its way."""
    status = response.status.value
    title = (f"{'依先前設定｜' if outdated else ''}{GAME_NAMES[request['game']]}｜"
             f"{MODE_NAMES[request['mode']]}模式｜{status_name(response, loading)}")
    # shortfall, suspensions and the relaxation log always precede the numbers, never collapsed
    produced = status in ("FEASIBLE", "PARTIAL")
    (st.success if status == "FEASIBLE" else st.warning if produced else st.error)(title)
    _run_facts(response, seconds)
    _shortfall(response)
    if time_limited(response):
        st.info(BUSY_NOTE)
    suspended_table(response.suspended, loading)
    _comparison(request, response)
    _relaxation_log(response)
    if produced:
        found = found or analysis.analyse(request, response)
        assert found is not None  # these two states always hold tickets
        st.markdown("**選號結果**")
        _tickets(response, found)
        source = {"user": USER_INPUT, "daily": "每日來源（待年度檔核對）",
                  "history": "歷史資料"}.get(response.previous_source or "")
        st.caption(f"亂數種子：{response.seed}"
                   + (f"　上期號碼來源：{source}" if source else "")
                   + f"　版本：{response.rng_version}")
        _coverage(request, response, found)
        from . import ticket_view, union_view  # on first use: not paid for at cold start (T-96)
        union_view.render(request["game"], response.tickets)
        ticket_view.render(request["game"], response.tickets)
        _applied(request, response, found, loading)
        _explain(request, response, found, loading)
    else:
        reasons = [translate(m) for m in response.diagnostics.messages] or ["引擎未提供原因。"]
        if loading and status == "DATA_UNAVAILABLE":  # "S06: needs ...": the locked ones
            reasons = [f"{condition_label(m.split(':')[0])}（已鎖定）："
                       f"{_awaited(m.split(': ', 1)[1])}" for m in response.diagnostics.messages]
        st.markdown("**原因**\n" + "\n".join(f"- {r}" for r in reasons))
        tips = suggestions(response)
        if loading and status == "DATA_UNAVAILABLE":
            tips = ["等資料載入完成後再按一次「產生號碼」。"] + tips
        if status == "INFEASIBLE" and request["mode"] == "strict":
            tips = tips + ["或改用「自動放寬」模式（只放寬未鎖定的軟性條件）。"]
        st.markdown("**可以調整**\n" + "\n".join(f"- {t}" for t in tips))
        st.caption(f"亂數種子：{NOT_AVAILABLE if response.seed is None else response.seed}"
                   f"　版本：{response.rng_version}")
    _pass_counts(response)

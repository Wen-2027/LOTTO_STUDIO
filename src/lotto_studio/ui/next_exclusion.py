"""T-187: research exclusion rules applied to the next draw on the selection page (SPEC 10).

Drawn only with LOTTO_RESEARCH=1; switched off until the user switches it on and names the
rules. Switched off, or with no rule named, or without usable data, the request is returned
as it came. The menu shows each rule's rating, the research page's own
(research_view.ratings_of); a rule rated 已淘汰 cannot be applied. Ratings are worked out only
once the switch is on, then kept for the session until the history changes. Otherwise the
rules' sets for the next draw are combined (backtest.combine: none locked, rules give way for
the ticket count, required and hand-typed numbers never do) and added to the request's
excluded numbers, which the engine holds as hard. What was applied and what gave way is shown
here and again with the result.

What the page says about the rules follows their ratings; it never claims better odds.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Collection, Mapping, Sequence

import streamlit as st

from ..backtest import exclusion, reverify
from ..backtest.combine import next_draw
from ..domain.games import GAMES
from ..domain.models import Draw
from . import local_data
from .panel import _freshness, previous_basis
from .research_view import describe, held_ratings, ratings_of
from .texts import NO_DATA, NOT_ENABLED
from .widgets import corroborated_warning, init

NONE_SUPPORTED = ("目前沒有任何排除規則已證實有效；套用研究排除**不會提高中獎率**，"
                  "任何一注的中獎機率都不變。只供研究。")
NOT_RATED = ("本頁不宣稱套用研究排除會提高中獎率。各規則目前的歷史評級在開啟研究排除後顯示。"
             "只供研究。")
NOT_UP_TO_DATE = "歷史資料沒有接到最近一次開獎（缺期、較新期別未納入或無法確認），無法推算下一期。"


@dataclass(frozen=True)
class Record:
    """What the rules did to one request."""
    sets: tuple[tuple[exclusion.Rule, tuple[int, ...]], ...]  # registration order
    relaxed: tuple[exclusion.Rule, ...]
    added: tuple[int, ...]   # put into the excluded numbers beyond the hand-typed ones
    spared: tuple[int, ...]  # required numbers a rule would have left out
    feasible: bool
    m: int
    usable: int              # first-zone numbers left
    ratings: tuple[tuple[exclusion.Rule, str], ...]  # of every rule, when this was made

    @property
    def note(self) -> str:
        rated = dict(self.ratings)
        used = [rule for rule, values in self.sets if values and rule not in self.relaxed]
        proven = used and all(rated[rule] == exclusion.SUPPORTED for rule in used)
        word = "歷史評級「證據成立」，不保證未來" if proven else "未證實有效"
        return f"研究排除併入 {len(self.added)} 號（{word}）"


def statement(ratings: Mapping[exclusion.Rule, str] | None) -> str:
    """What may be said about the rules, given their ratings (None: not worked out)."""
    if ratings is None:
        return NOT_RATED
    named = [describe(rule) for rule, rating in ratings.items() if rating == exclusion.SUPPORTED]
    if not named:
        return NONE_SUPPORTED
    return (f"目前歷史評級列「證據成立」的排除規則：{'；'.join(named)}。評級只說明歷史、不保證未來；"
            "本頁不宣稱套用研究排除會提高中獎率。只供研究。")


def unavailable(data: local_data.LocalData | None, newer: Mapping[str, Any] | None,
                drawn: Sequence[str] | None) -> str:
    """Why the next draw's sets cannot be worked out; "" if they can."""
    if data is None:
        return f"{NOT_ENABLED}（{NO_DATA}）。"
    if data.problem:
        return "開獎資料未載入。"
    # the same test as for the previous draw: an older draw is never passed off as the last
    if data.newer_unverified or previous_basis(
            data.last_date, newer and newer["date"], drawn) != "history":
        return NOT_UP_TO_DATE
    return "" if data.draws else f"{NOT_ENABLED}（{NO_DATA}）。"


def merge(request: dict[str, Any], rules: Collection[exclusion.Rule], draws: Sequence[Draw],
          ratings: Mapping[exclusion.Rule, str]) -> tuple[dict[str, Any], Record | None]:
    """The request with the rules' numbers for the draw after `draws` added to its excluded
    ones, and the record. The very same request when nothing is added. A rule rated 已淘汰 is
    left out, named or not."""
    game = request["game"]
    hand, include = set(request.get("exclude", ())), set(request.get("include", ()))
    chosen = [rule for rule in exclusion.registered(game)
              if rule in rules and ratings[rule] != exclusion.RETIRED]
    if not chosen or hand & include:  # the engine refuses such a request itself
        return request, None
    sets, got = next_draw(game, request["m"], chosen, draws, hand=hand,
                          disjoint=request["h4_disjoint"], include=include)
    added = tuple(sorted(got.excluded - hand))
    record = Record(tuple((rule, tuple(sorted(values))) for rule, values in sets.items()),
                    got.relaxed, added, tuple(sorted(got.spared)), got.feasible, request["m"],
                    GAMES[game].n - len(got.excluded), tuple(ratings.items()))
    return ({**request, "exclude": sorted(got.excluded)} if added else request), record


def _listed(numbers: Sequence[int]) -> str:
    return "、".join(f"{x:02d}" for x in numbers) or "無"


def show(record: Record) -> None:
    """The exclusion set of each rule and whether it was applied or gave way."""
    lines, rated = [], dict(record.ratings)
    for rule, values in record.sets:
        state = ("**放寬（未套用）**" if rule in record.relaxed else
                 "套用" if values else "本期沒有排除號碼（或期數不足、尚不能判定）")
        lines.append(f"- {describe(rule)}｜{rated[rule]}：{_listed(values)}　{state}")
    st.markdown("\n".join(lines))
    if not record.feasible:
        st.warning("手動排除後可用號碼已不足，研究規則全部放寬（未套用）；手動排除不放寬。")
    elif record.relaxed:
        st.warning(f"為保留 {record.m} 注所需的號碼，放寬了 {len(record.relaxed)} 條研究規則"
                   "（登錄順序在後者先放寬，放得下的再放回）。必選號與手動排除沒有放寬。")
    if record.spared:
        st.info(f"必選號 {_listed(record.spared)} 原本會被研究規則排除，已保留。")
    st.markdown(f"併入排除號（{len(record.added)} 個）：{_listed(record.added)}；"
                f"第一區可用號碼 {record.usable} 個。")


def of_result(record: Record, response: Any) -> None:
    """Above a result made with the rules: what was added for it."""
    st.markdown("**本結果使用的研究排除**")
    st.caption(statement(dict(record.ratings)) + "下方的「排除號」與存入的紀錄包含併入的號碼。")
    show(record)
    if record.added and (response.relaxation_log or response.status.value != "FEASIBLE"):
        st.warning("引擎把併入的排除號視為硬性條件：下面的放寬、部分結果或無解可能由研究排除造成。"
                   "關閉「套用研究排除」即回到原設定。")


def section(request: dict[str, Any]) -> tuple[dict[str, Any], Record | None]:
    """The switch, the rules and the next draw's sets; returns the request to generate with."""
    code = request["game"]
    data = local_data.current(
        code, every_segment=any(entry.game == code for entry in reverify.REGISTERED))
    loaded = data if data is not None and not data.problem else None
    health = None if loaded is None else local_data.current_health(code)
    newer, _, drawn = _freshness(loaded, health)
    reason = unavailable(data, newer, drawn)
    rules = {describe(rule): rule for rule in exclusion.registered(code)}
    with st.expander("研究排除（下一期）", key="research_next_box"):
        said = st.empty()
        on = st.toggle("套用研究排除", key=init(f"w_research_next_{code}", False),
                       disabled=bool(reason))
        ratings = None
        if not reason:
            parts = (*data.earlier, data.draws)
            if on:
                with st.spinner("計算各規則歷史評級……"):
                    ratings = ratings_of(code, parts)
            else:  # nothing is worked out for a switch that was never turned on
                ratings = held_ratings(code, parts)
        said.caption(statement(ratings))
        fallen = [] if ratings is None else [
            name for name, rule in rules.items() if ratings[rule] == exclusion.RETIRED]
        chosen = st.multiselect(
            "排除規則（後為歷史評級）", [name for name in rules if name not in fallen],
            format_func=lambda name: (name if ratings is None
                                      else f"{name}｜{ratings[rules[name]]}"),
            key=init(f"w_research_rules_{code}", []),
            disabled=bool(reason) or not on, placeholder="不選")
        if fallen:
            st.caption(f"「{exclusion.RETIRED}」不可套用（{len(fallen)} 條）：{'；'.join(fallen)}")
        if reason:
            st.caption(f"{reason}本次不套用研究排除。")
            return request, None
        if not on:
            return request, None
        merged, record = merge(request, [rules[name] for name in chosen], data.draws, ratings)
        if record is None:
            st.caption("未選規則，或必選號與排除號衝突：本次不套用研究排除。")
            return request, None
        st.caption(f"只用截至期別 {data.last_period} 已開出的歷史推算下一期。"
                   "併入後引擎視同硬性排除；通過組合比例與回測不含研究排除。")
        corroborated_warning("本段歷史", data.corroborated_boundaries)
        show(record)
    return merged, record

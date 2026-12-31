"""T-187: research exclusion rules for the next draw on the selection page (SPEC 10, D-113).

An exploratory soft constraint chosen by the user: drawn only with LOTTO_RESEARCH=1, off
until switched on, no rule preselected. The menu shows each rule's latest rating, the
research page's own (research_view.ratings_of), with its sample size and data date; a rule
rated 已淘汰 (demotion by re-verification reads the same) cannot be applied. No data, or
data that is stale, short of a period or not up to the last draw: nothing is applied, and
the page says so.

The rules' numbers never enter the request: the hand-typed excluded and included numbers
stay as typed, and the back-test, pass ratios and settings files get no research number.
`solve` tries copies of the request with the rules' numbers added, in strict mode, so no
condition moves. A copy that cannot give every ticket releases one rule (latest registered
first) and the next is tried. With none left the request runs as the user set it: its own
conditions are relaxed only after every research rule that stood in the way has given way.

One click has the request's time and node limits in all (SPEC 5.1, 30 s and 2,000,000 nodes),
the tries included. Together they may take at most a third of each; the request as the user set
it then runs with what is left, and the node count of the result is that of every run. Only a FEASIBLE try is taken: a PARTIAL one is never passed on as the answer.

Nothing here claims better odds.
"""
from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass
from typing import Any, Callable, Collection, Mapping, Sequence

import streamlit as st

from ..backtest import exclusion
from ..backtest.combine import combine, next_draw
from ..domain.games import GAMES
from ..domain.models import DEFAULT_NODE_LIMIT, DEFAULT_TIME_LIMIT_MS, Draw, Response, Status
from ..engine import generate
from . import local_data
from .messages import translate
from .panel import _freshness, previous_basis
from .research_view import Rated, describe, held_ratings, ratings_of
from .texts import LOADING, NO_DATA, NOT_ENABLED, condition_label
from .widgets import corroborated_warning, init

EXPLORATORY = (exclusion.TOO_FEW, exclusion.NOT_BEYOND_CHANCE)
# all the tries with research numbers, out of the request's own limits; past them, none is
# applied. TRIAL_SHARE holds for time and for nodes
TRIAL_BUDGET_S, TRIAL_SHARE = 10.0, 1 / 3
NOT_RATED = ("研究排除是使用者自選的探索性軟限制：不推薦、不自動開啟，也不宣稱提高任何一注的"
             "中獎機率。各規則的歷史評級在開啟後顯示。只供研究。")
NOT_UP_TO_DATE = "歷史資料沒有接到最近一次開獎（缺期、較新期別未納入或無法確認），無法推算下一期。"
MISSING = "有應入庫而未入庫的期別（缺期），不用來推算下一期。"
STALE = "歷史資料已過期（最新一期距今超過 7 天），不用來推算下一期。"
NO_ROOM = "併用後剩餘號碼不足本次注數"
HAND_ONLY = "手動排除後可用號碼已不足，研究排除全部不套用"
CONFLICT = "必選號與手動排除號衝突"
OUT_OF_TIME = "逐條嘗試超過時間上限，其餘研究排除全部不套用"
OUT_OF_NODES = "逐條嘗試用完節點份額，其餘研究排除全部不套用"


@dataclass(frozen=True)
class Plan:
    """What the user chose, before anything is generated."""
    sets: tuple[tuple[exclusion.Rule, tuple[int, ...]], ...]  # next draw, registration order
    ratings: tuple[tuple[exclusion.Rule, Rated], ...]         # of every rule
    period: str  # the last period read
    date: str    # ... and its date: what the ratings and the sets are as of

    @property
    def note(self) -> str:
        return f"研究排除（探索性軟限制）{len(self.sets)} 條"


@dataclass(frozen=True)
class Record:
    """What became of a plan in one result."""
    plan: Plan
    released: tuple[tuple[exclusion.Rule, str], ...]  # not applied, with why
    added: tuple[int, ...]   # left out of this result beyond the hand-typed numbers
    spared: tuple[int, ...]  # required numbers a rule would have left out
    usable: int              # first-zone numbers left
    conditions: tuple[str, ...]  # the user's own, relaxed by the engine once rules gave way

    @property
    def applied(self) -> tuple[exclusion.Rule, ...]:
        out = {rule for rule, _ in self.released}
        return tuple(rule for rule, values in self.plan.sets
                     if rule not in out and set(values) & set(self.added))

    def saved(self) -> dict[str, Any]:
        """The research part of a saved record (records.research_of checks its form)."""
        return {"applied": [rule_id(rule) for rule in self.applied],
                "released": [rule_id(rule) for rule, _ in self.released],
                "excluded": list(self.added), "conditions_relaxed": list(self.conditions),
                **({"through": self.plan.period} if self.plan.period else {})}


def rule_id(rule: exclusion.Rule) -> str:
    return "-".join([rule.code, *(f"{x:g}" for x in rule.args)])


def statement(ratings: Mapping[exclusion.Rule, Rated] | None, date: str = "") -> str:
    """What may be said about the rules, given their ratings (None: not worked out)."""
    if ratings is None:
        return NOT_RATED
    counts = Counter(rating for rating, _ in ratings.values())
    said = "、".join(f"「{rating}」{counts[rating]} 條" for rating in
                    (exclusion.SUPPORTED, *EXPLORATORY, exclusion.RETIRED))
    return (f"目前歷史評級（資料截至 {date}）：{said}。"
            f"「{'」「'.join(EXPLORATORY)}」僅供探索，不推薦、不強制排除。"
            "評級只說明歷史、不保證未來；本工具不宣稱套用研究排除會提高任何一注的中獎機率。"
            "只供研究。")


def label(name: str, rated: Rated, date: str) -> str:
    rating, triggers = rated
    only = "（僅供探索）" if rating in EXPLORATORY else ""
    return f"{name}｜{rating}{only}｜{triggers:,} 觸發期，截至 {date}"


def unavailable(data: local_data.LocalData | None, newer: Mapping[str, Any] | None,
                drawn: Sequence[str] | None, overdue: Sequence[str] = ()) -> str:
    """Why the next draw's sets cannot be worked out; "" if they can."""
    if data is None:
        return f"{NOT_ENABLED}（{NO_DATA}）。"
    if data.problem:
        return f"{LOADING}。" if local_data.loading() else "開獎資料未載入。"
    # the same test as for the previous draw: an older draw is never passed off as the last
    if data.newer_unverified or previous_basis(
            data.last_date, newer and newer["date"], drawn) != "history":
        return NOT_UP_TO_DATE
    if overdue:
        return MISSING
    if data.stale:
        return STALE
    return "" if data.draws else f"{NOT_ENABLED}（{NO_DATA}）。"


def plan_of(game: str, m: int, rules: Collection[exclusion.Rule], draws: Sequence[Draw],
            ratings: Mapping[exclusion.Rule, Rated], period: str, date: str) -> Plan | None:
    """The plan for the draw after `draws`. A rule rated 已淘汰 is left out, named or not."""
    chosen = [rule for rule in exclusion.registered(game)
              if rule in rules and ratings[rule][0] != exclusion.RETIRED]
    if not chosen:
        return None
    sets, _ = next_draw(game, m, chosen, draws)
    return Plan(tuple((rule, tuple(sorted(sets[rule]))) for rule in chosen),
                tuple(ratings.items()), period, date)


def _why(response: Response) -> str:
    # short of the tickets with nothing proven: a limit ended the search
    if response.status == Status.UNKNOWN or (
            response.status == Status.PARTIAL and response.diagnostics.proof is None):
        said = "套用時在時間或節點上限內無法確認可完整產生"
    else:
        said = "套用時無法完整產生（衝突或無解）"
    first = response.diagnostics.messages[:1]
    return said + (f"：{translate(first[0])}" if first else "")


def _fitting(request: Mapping[str, Any], plan: Plan, hand: set[int], include: set[int],
             sets: Mapping[exclusion.Rule, set[int]]
             ) -> tuple[dict[exclusion.Rule, str], list[exclusion.Rule]]:
    """(released with why, rules worth a try): what is settled before anything is run."""
    if hand & include:  # the engine refuses the request itself; nothing is added to it
        return dict.fromkeys(sets, CONFLICT), []
    got = combine(request["game"], request["m"], [(r, set(v)) for r, v in plan.sets], hand=hand,
                  disjoint=request["h4_disjoint"], include=include)
    released = dict.fromkeys(got.relaxed, NO_ROOM if got.feasible else HAND_ONLY)
    return released, [rule for rule in got.applied if sets[rule] - hand]


def _record(game: str, plan: Plan, released: Mapping[exclusion.Rule, str], hand: set[int],
            include: set[int], sets: Mapping[exclusion.Rule, set[int]], used: set[int],
            response: Response) -> Record:
    # a released rule whose numbers the others leave out anyway is in effect
    return Record(
        plan, tuple((rule, released[rule]) for rule, _ in plan.sets
                    if rule in released and not sets[rule] <= used),
        tuple(sorted(used - hand)),
        tuple(sorted(include & set().union(*(set(v) for r, v in plan.sets
                                             if r not in released)))),
        GAMES[game].n - len(used),
        tuple(dict.fromkeys(entry.condition for entry in response.relaxation_log)))


def solve(request: dict[str, Any], plan: Plan,
          run: Callable[[dict[str, Any]], Response] = generate,
          clock: Callable[[], float] = time.monotonic) -> tuple[Response, Record]:
    """The response to show and what became of the plan. `request` is not changed."""
    game = request["game"]
    hand, include = set(request.get("exclude", ())), set(request.get("include", ()))
    sets = {rule: set(values) - include for rule, values in plan.sets}
    released, kept = _fitting(request, plan, hand, include, sets)

    def union(rules: Collection[exclusion.Rule]) -> set[int]:
        return hand.union(*(sets[rule] for rule in rules))

    total_ms = request.get("time_limit_ms", DEFAULT_TIME_LIMIT_MS)  # for the whole click
    trials_s = min(TRIAL_BUDGET_S, total_ms / 1000 * TRIAL_SHARE)
    total_nodes = request.get("node_limit", DEFAULT_NODE_LIMIT)  # likewise
    trial_nodes, spent = int(total_nodes * TRIAL_SHARE), 0
    response, used, ran, started = None, hand, False, clock()
    while kept:
        left = trials_s - (clock() - started)
        nodes_left = trial_nodes - spent
        if left <= 0 or nodes_left <= 0:
            released.update(dict.fromkeys(kept, OUT_OF_TIME if left <= 0 else OUT_OF_NODES))
            break
        tried, ran = run({**request, "mode": "strict", "exclude": sorted(union(kept)),
                          "time_limit_ms": int(left * 1000) + 1, "node_limit": nodes_left}), True
        spent += tried.diagnostics.nodes
        if tried.status == Status.FEASIBLE:
            response, used = tried, union(kept)
            break
        why = _why(tried)
        if tried.status in (Status.INVALID_REQUEST, Status.DATA_UNAVAILABLE):
            released.update(dict.fromkeys(kept, why))  # not something a rule can cure
            break
        before = union(kept)
        while kept and union(kept) == before:  # a rule others cover changes nothing
            released[kept.pop()] = why
    if response is None:
        final = request
        if ran:  # the tries are paid out of the same limits
            spent_ms = int((clock() - started) * 1000)
            final = {**request, "time_limit_ms": max(1, total_ms - spent_ms),
                     **({"node_limit": total_nodes - spent} if spent else {})}
        response = run(final)
        spent += response.diagnostics.nodes
    response.diagnostics.nodes = spent  # of every run of this click
    return response, _record(game, plan, released, hand, include, sets, used, response)


def _listed(numbers: Sequence[int]) -> str:
    return "、".join(f"{x:02d}" for x in numbers) or "無"


def _rule_lines(plan: Plan, state: Callable[[exclusion.Rule, Sequence[int]], str]) -> None:
    rated = dict(plan.ratings)
    st.markdown("\n".join(
        f"- {label(describe(rule), rated[rule], plan.date)}：{_listed(values)}"
        f"{state(rule, values)}" for rule, values in plan.sets))


_NOTHING = "　本期沒有排除號碼（或期數不足、尚不能判定）"


def show(record: Record) -> None:
    """The set of each chosen rule and whether it was applied or gave way, with why."""
    released, applied = dict(record.released), record.applied

    def state(rule: exclusion.Rule, values: Sequence[int]) -> str:
        if rule in released:
            return f"　**放寬（未套用）**：{released[rule]}"
        if rule in applied:
            return "　套用"
        return "　沒有新增（號碼已在手動排除或為必選號）" if values else _NOTHING

    _rule_lines(record.plan, state)
    if record.released:
        st.warning(f"研究排除放寬了 {len(record.released)} 條（原因見上）。"
                   "必選號、手動排除與其他硬性條件沒有為研究排除讓步。")
    if record.conditions:
        st.warning("研究排除讓步後，原設定本身仍需自動放寬條件："
                   f"{'、'.join(condition_label(c) for c in record.conditions)}（見下方放寬紀錄）。")
    if record.spared:
        st.info(f"必選號 {_listed(record.spared)} 原本會被研究規則排除，已保留。")
    st.markdown(f"研究排除號（{len(record.added)} 個，與手動排除號分開）：{_listed(record.added)}；"
                f"第一區可用號碼 {record.usable} 個。")


def of_result(record: Record) -> None:
    """Above a result made with a plan."""
    st.markdown("**本結果的研究排除（探索性軟限制，使用者自選）**")
    st.caption(statement(dict(record.plan.ratings), record.plan.date))
    show(record)
    included = ("「可行組合數」與「同時通過全部條件」含本次套用的研究排除；"
                if record.added else "")
    st.caption(f"{included}各條件單獨通過的組合數、通過組合比例與回測**不含研究排除**。")


def _availability(code: str) -> tuple[local_data.LocalData | None,
                                      local_data.Health | None, str]:
    """(data, its health, why the next draw's sets cannot be worked out or "")."""
    data = local_data.current(code, every_segment=True)  # the ratings read them all
    loaded = data if data is not None and not data.problem else None
    health = None if loaded is None else local_data.current_health(code)
    newer, overdue, drawn = _freshness(loaded, health)
    return data, health, unavailable(data, newer, drawn, overdue)


def _ratings(code: str, data: local_data.LocalData,
             on: bool) -> Mapping[exclusion.Rule, Rated] | None:
    parts = (*data.earlier, data.draws)
    if on:
        with st.spinner("計算各規則歷史評級……"):
            return ratings_of(code, parts)
    # nothing is worked out for a switch that was never turned on
    return held_ratings(code, parts)


def _rated_note(said: Any, data: local_data.LocalData | None,
                health: local_data.Health | None,
                ratings: Mapping[exclusion.Rule, Rated] | None, date: str) -> None:
    said.caption(statement(ratings, date))
    if ratings is not None and health is not None:  # joins of the earlier segments
        corroborated_warning("評級所用的較早區段", [
            year for year in health.corroborated_boundaries
            if year not in data.corroborated_boundaries])


def _menu(rules: Mapping[str, exclusion.Rule], ratings: Mapping[exclusion.Rule, Rated] | None,
          date: str, picked: str, disabled: bool) -> tuple[list[str], list[str]]:
    """The rules to pick from: (chosen now, chosen earlier and retired since)."""
    fallen = [] if ratings is None else [
        name for name, rule in rules.items() if ratings[rule][0] == exclusion.RETIRED]
    dropped = [name for name in st.session_state.get(picked, []) if name in fallen]
    chosen = st.multiselect(
        "排除規則（後為歷史評級、樣本與資料日期）",
        [name for name in rules if name not in fallen],
        format_func=lambda name: (name if ratings is None
                                  else label(name, ratings[rules[name]], date)),
        key=init(picked, []), disabled=disabled, placeholder="不選")
    if fallen:
        st.caption(f"「{exclusion.RETIRED}」不可套用（{len(fallen)} 條）：{'；'.join(fallen)}")
    return chosen, dropped


def _plan_note(plan: Plan | None, data: local_data.LocalData) -> None:
    if plan is None:
        st.caption("未選規則：本次不套用研究排除。")
        return
    st.caption(f"只用本段歷史（期別 {data.first_period}～{data.last_period}）推算下一期。"
               "產生號碼時，衝突或無解先逐條放寬研究排除；"
               f"研究試算最多 {TRIAL_BUDGET_S:g} 秒，與原設定合用同一次時間上限。"
               "通過組合比例與回測不含研究排除。")
    corroborated_warning("本段歷史", data.corroborated_boundaries)
    _rule_lines(plan, lambda _, values: "" if values else _NOTHING)


def section(request: Mapping[str, Any]) -> Plan | None:
    """The switch and the rules; the plan to generate with, else None."""
    code = request["game"]
    data, health, reason = _availability(code)
    rules = {describe(rule): rule for rule in exclusion.registered(code)}
    switch, picked = f"w_research_next_{code}", f"w_research_rules_{code}"
    with st.expander("研究排除（下一期｜探索性軟限制）", key="research_next_box"):
        said = st.empty()
        on = st.toggle("套用研究排除（使用者自選）", key=init(switch, False),
                       disabled=bool(reason))
        ratings = None
        if not reason:
            ratings = _ratings(code, data, on)
        date = "" if ratings is None else data.last_date
        _rated_note(said, data, health, ratings, date)
        chosen, dropped = _menu(rules, ratings, date, picked, bool(reason) or not on)
        plan = None
        if not reason and on:
            plan = plan_of(code, request["m"], [rules[name] for name in chosen], data.draws,
                           ratings, data.last_period, data.last_date)
            _plan_note(plan, data)
    # outside the fold: a switch left on is never ignored in silence
    if reason and st.session_state.get(switch):
        st.warning(f"研究排除本次未套用：{reason}")
    if dropped:
        st.warning(f"先前所選規則現為「{exclusion.RETIRED}」，本次不套用：{'；'.join(dropped)}")
    return plan

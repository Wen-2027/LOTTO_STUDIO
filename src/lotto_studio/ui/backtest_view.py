"""Back-test page (SPEC 6.2, 6.3, T-51): settings, period, results and the random-ticket baseline.

The walk, the exact baseline and the tests are the backtest module's own; this page only
chooses their inputs and shows the report. Nothing runs without the button, the number
of judged periods is capped and a total time budget stops a slow run between periods.
A long back-test (backtest.resumable) takes a range fixed in advance, in such batches, and
shows nothing but progress until the whole range is judged. Until then its settings are
locked: they are listed as fixed at the start, and only a confirmed discard ends the run.
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter
from collections.abc import Mapping
from typing import Any, Sequence

import streamlit as st

from ..backtest import (Backtest, EngineStrategy, cell_pmf, compare, exact_baseline,
                        random_strategy, report, walk_forward)
from ..backtest import resumable
from ..backtest.walk import PeriodResult, Strategy
from ..domain.conditions import CONDITION_IDS, DEFAULT_RELAX_ORDER, default_conditions
from ..domain.games import GAMES, PICK
from ..domain.models import Draw
from . import charts, local_data
from .limits import DEFAULT_TICKETS, ticket_cap
from .attribution import attribution_line
from .flags import research_enabled
from .main_stats_view import no_figures
from .messages import STATUS_NAMES
from .prize import presumed_note, rule_notes
from .texts import (GAME_NAMES, MODE_NAMES, condition_label, format_condition,
                    segment_name)
from .widgets import capped_input, corroborated_warning, init, period_span

STRATEGY_NAMES = {"engine": "本工具引擎", "random": "隨機選號（對照）"}
SOURCE_NAMES = {"default": "預設條件", "selection": "策略選號頁上次產生號碼時的設定"}
# (most periods, preset) per strategy: the engine takes seconds per period
PERIOD_LIMITS = {"engine": (30, 10), "random": (500, 100)}
TIME_BUDGET_S = 300  # checked between periods
WAYS = {"short": "短回測（一次完成）", "long": "長回測（分批接續）"}
LONG_RUNS = "backtest_batch"  # session: game -> resumable.LongRun (remote._drop clears it)
LONG_PRESET = 100  # periods of the range offered at first
LONG_NOTE = ("整段完成後才顯示命中與檢定，避免看到中途結果才決定何時停。開始後到整段完成前，策略、"
             "設定、種子與期間會鎖定，要改須先捨棄進度（會再確認一次）；資料或計算程式更新時，"
             "進度仍會捨棄。進度只存在本次工作階段：重新整理、斷線、登出或伺服器重啟後須從頭計算；"
             "逐期結果會透露開獎號碼，不提供下載。")
ALPHA = 0.05
BASELINE_NAME = "隨機票券基準（精確計算）"
# the walk supplies the first three itself; chosen numbers are not part of a strategy (SPEC 11)
_NOT_SETTINGS = ("history", "previous_draw", "previous_from", "seed", "include", "exclude",
                 "include_second", "exclude_second", "include_scope")


def remember_settings(request: Mapping[str, Any]) -> None:
    """Keep the settings of a selection-page request, one per game, without any draw data."""
    st.session_state.setdefault("selection_settings", {})[request["game"]] = {
        k: v for k, v in request.items() if k not in _NOT_SETTINGS}


def _saved_settings(game: str) -> dict[str, Any] | None:
    """Settings of this game's last request of the selection page; another game keeps its own."""
    saved = st.session_state.get("selection_settings", {}).get(game)
    return None if saved is None else dict(saved)


def _settings(game: str, strategy: str) -> dict[str, Any]:
    """Draws the setting widgets; returns what is fixed before the run."""
    source = "default"
    if strategy == "engine":
        source = st.radio("引擎條件", list(SOURCE_NAMES), format_func=SOURCE_NAMES.__getitem__,
                          horizontal=True, key=init("w_bt_source", "default"))
    saved = _saved_settings(game) if source == "selection" else None
    if source == "selection" and saved is None:
        st.caption("這個彩種在本次工作階段還沒有在策略選號頁產生過號碼，改用預設條件。")
    if saved is None:
        cap = ticket_cap(GAMES[game], True, True)
        m = capped_input("每期注數", f"每期注數（上限 {cap}）", 1, cap,
                         init(f"w_bt_{game}_m", DEFAULT_TICKETS))
        settings: dict[str, Any] = {"game": game, "m": m, "mode": "auto_relax",
                                    "h4_disjoint": True}
        if GAMES[game].second_n:
            settings["h6_second_disjoint"] = True
    else:
        settings = saved
        st.caption(f"注數 {settings['m']}、模式 {MODE_NAMES.get(settings['mode'], settings['mode'])}，"
                   "沿用策略選號頁；手動輸入的上期號碼、必選號、排除號（含排除尾數）"
                   "與第二區指定皆不套用。")
    seed = capped_input("亂數種子", "亂數種子", 0, 2**32 - 1, init("w_bt_seed", 1))
    return {**settings, "seed": seed}


def _rule_rows(name: str, settings: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Mode, relaxation order, H4 and H6 a run goes by; the random control has only H4 and H6."""
    rows = []
    if name == "engine":
        mode = settings.get("mode", "auto_relax")
        order = tuple(settings.get("relax_order") or DEFAULT_RELAX_ORDER)
        kind = "原順序" if order == DEFAULT_RELAX_ORDER else "自訂"
        rows += [("模式", MODE_NAMES.get(mode, mode)),
                 ("放寬順序", f"{kind}：{'、'.join(order)}" if mode == "auto_relax"
                  else "不適用（嚴格模式不放寬）")]
    rows.append(("H4 跨組零重疊", "開" if settings.get("h4_disjoint", True) else "關"))
    if GAMES[settings["game"]].second_n:
        rows.append(("H6 第二區跨組不重複",
                     "開" if settings.get("h6_second_disjoint", True) else "關"))
    return rows


def _window(game: str, strategy: str, draws: Sequence[Draw]) -> tuple[int, int]:
    """(warmup, stop) of the judged periods inside the segment."""
    periods = [d.period for d in draws]
    end_key = f"w_bt_{game}_end"
    if st.session_state.get(end_key, periods[-1]) not in periods:  # the data changed
        del st.session_state[end_key]
    end = st.selectbox("判定期間的最後一期", periods[::-1], key=init(end_key, periods[-1]))
    stop = periods.index(end) + 1
    most, preset = PERIOD_LIMITS[strategy]
    count = capped_input("判定期數", f"判定期數（上限 {most}）", 1, min(most, stop),
                         init(f"w_bt_periods_{strategy}", preset))
    return stop - count, stop


def _walk(game: str, draws: Sequence[Draw], strategy: Strategy, warmup: int,
          stop: int) -> Backtest:
    """walk_forward one period at a time, for the progress bar and the time budget."""
    bar = st.progress(0.0, text="回測中……")
    deadline = time.monotonic() + TIME_BUDGET_S
    result = None
    for t in range(warmup, stop):
        part = walk_forward(game, draws, strategy, warmup=t, stop=t + 1)
        if result is None:
            result = part
        else:
            result.periods.extend(part.periods)
        done = t + 1 - warmup
        bar.progress(done / (stop - warmup), text=f"回測中……已完成 {done}／{stop - warmup} 期")
        if time.monotonic() > deadline:
            break
    bar.empty()
    assert result is not None
    return result


def assess(result: Backtest, settings: dict[str, Any], configurations: int, *,
           h4: bool, h6: bool) -> dict[str, Any]:
    """Exact baseline, checks and report of one finished walk."""
    baseline = exact_baseline(result, h4_disjoint=h4, h6_second_disjoint=h6)
    checks = compare(result, baseline, alpha=ALPHA, configurations=configurations)
    return report(result, baseline, checks, settings, alpha=ALPHA,
                  configurations=configurations)


def count_runs(entries: Sequence[tuple[str, dict[str, Any], Backtest]]) -> int:
    """Adds (strategy, settings, walk) entries to what this session has compared and says how
    many there are: every distinct run counts as one more setting (SPEC 6.2)."""
    runs = st.session_state.setdefault("backtest_runs", set())
    runs.update(json.dumps([name, settings, result.periods[0].period,
                            result.periods[-1].period], sort_keys=True)
                for name, settings, result in entries)
    return len(runs)


def compared() -> int:
    """How many distinct runs this session has compared by now."""
    return len(st.session_state.get("backtest_runs", ()))


def verdict(p_value: float, checks: int, configurations: int) -> str:
    """Judged when shown, against all compared by then: a result kept on the page while more
    settings are tried would otherwise stay at its first, wider level (SPEC 8)."""
    return "是" if p_value < ALPHA / (checks * configurations) else "否"


def _strategy(name: str, settings: dict[str, Any]) -> Strategy:
    if name == "engine":
        return EngineStrategy(settings)
    return random_strategy(settings["game"], settings["m"], settings["seed"],
                           h4_disjoint=settings.get("h4_disjoint", True),
                           h6_second_disjoint=settings.get("h6_second_disjoint", True))


def _outcome(name: str, settings: dict[str, Any], result: Backtest, requested: int,
             statuses: dict[str, int]) -> dict[str, Any]:
    """A finished walk with its baseline, reduced to what the page shows."""
    out = {"requested": requested, "judged": len(result.periods), "statuses": statuses,
           "report": None}
    if any(p.tickets for p in result.periods):
        configurations = count_runs([(name, settings, result)])
        out["report"] = assess(result, settings, configurations,
                               h4=settings.get("h4_disjoint", True),
                               h6=settings.get("h6_second_disjoint", True))
        out["configurations"] = configurations
    return out


def run(draws: Sequence[Draw], name: str, settings: dict[str, Any], warmup: int,
        stop: int) -> dict[str, Any]:
    """One back-test with its baseline, reduced to what the page shows."""
    strategy = _strategy(name, settings)
    result = _walk(settings["game"], draws, strategy, warmup, stop)
    return _outcome(name, settings, result, stop - warmup,
                    dict(getattr(strategy, "statuses", {})))


def _batch(run_: resumable.LongRun, draws: Sequence[Draw]) -> None:
    """The next periods of a long run, kept in the session one at a time."""
    strategy = _strategy(run_.strategy, run_.settings)

    def judge(t: int) -> tuple[list[PeriodResult], Counter[str]]:
        before = Counter(getattr(strategy, "statuses", {}))
        part = walk_forward(run_.game, draws, strategy, warmup=t, stop=t + 1)
        return part.periods, Counter(getattr(strategy, "statuses", {})) - before

    bar = st.progress(run_.done / run_.total, text="回測中……")
    resumable.run_batch(run_, judge, PERIOD_LIMITS[run_.strategy][0], TIME_BUDGET_S,
                      lambda done: bar.progress(
                          done / run_.total, text=f"回測中……已完成 {done:,}／{run_.total:,} 期"))
    bar.empty()


_TIER_CHECK = re.compile(r"(.*) \(table from (\d+)\)")  # names made by backtest.compare


def _check_name(game: str, name: str) -> str:
    if name == "first-zone hits":
        return "第一區總命中數"
    if name == "special or second hits":
        return "選中特別號的注期數" if game == "L" else "第二區命中的注期數"
    if found := _TIER_CHECK.fullmatch(name):
        return f"{found[1]}（規則表起始期別 {found[2]}）"
    return name


def _conditions_table(settings: dict[str, Any]) -> None:
    spec = GAMES[settings["game"]]
    defaults, chosen = default_conditions(spec), settings.get("conditions", {})
    rows = []
    for cid in CONDITION_IDS:
        condition = {**defaults[cid].to_dict(), **chosen.get(cid, {})}
        rows.append({"條件": condition_label(cid), "內容": format_condition(cid, condition),
                     "鎖定": "是" if condition["enabled"] and condition["locked"] else ""})
    with st.expander("本次引擎條件"):
        st.table(rows, hide_index=True)


def _caveats(name: str, outcome: dict[str, Any]) -> None:
    if outcome["judged"] < outcome["requested"]:
        st.warning(f"達到總時間上限 {TIME_BUDGET_S} 秒，只完成 {outcome['requested']} 期中"
                   f"較早的 {outcome['judged']} 期；完成期數依執行速度而定。")
    if name != "engine":
        return
    st.caption("引擎各期狀態：" + "、".join(
        f"{STATUS_NAMES.get(k, k)} {v} 期" for k, v in outcome["statuses"].items()))
    st.caption("某期之前的歷史不足時，引擎會暫停對應的未鎖定條件（鎖定時該期沒有號碼）；"
               "本頁不逐期列出暫停情形。")


def _show(name: str, outcome: dict[str, Any]) -> None:
    data = outcome["report"]
    _caveats(name, outcome)
    if data is None:
        st.error("判定期間內沒有產生任何號碼，無法比較。")
        return
    game, settings = data["game"], data["settings"]
    checks, configurations = data["checks"], max(compared(), outcome["configurations"])
    st.info(f"判定 {data['judged_periods']:,} 期（期別 {data['judged_from']}～{data['judged_to']}），"
            f"之前有 {data['warmup_periods']:,} 期可作歷史；每期只讀取該期之前的資料。")
    st.table([{"項目": k, "值": v} for k, v in (
        ("策略", STRATEGY_NAMES[name]),
        ("彩種", GAME_NAMES[game]),
        ("每期注數", str(settings["m"])),
        *_rule_rows(name, settings),
        ("亂數種子", str(settings["seed"])),
        ("區段", f"{data['segment']['first_period']}～{data['segment']['last_period']}"),
        ("總注期數", f"{data['tickets']:,}"),
        ("沒有號碼的期數", f"{data['periods_without_tickets']:,}"),
        ("比較基準", BASELINE_NAME),
        ("顯著水準", f"{data['alpha']} 除以檢定數 {len(checks) * configurations}"
                     f"（本工作階段至今已比較 {configurations} 組設定）"),
    )], hide_index=True)
    st.markdown("**歷史雜湊 history_hash**")  # a table would push it off a phone's screen
    st.code(data["history_hash"], language=None, wrap_lines=True)
    if name == "engine":
        _conditions_table(settings)

    st.markdown(f"**與{BASELINE_NAME}對照**")
    level = data["alpha"] / (len(checks) * configurations)
    st.table([{
        "項目": _check_name(game, c["name"]),
        "實際": f"{c['observed']:,}",
        "隨機期望": f"{c['expected']:.2f}",
        "p 值": f"{c['p_value']:.4f}（{'二項精確' if c['method'] == 'binomial' else '組合精確'}）",
        "超出隨機範圍": verdict(c["p_value"], len(checks), configurations),
    } for c in checks], hide_index=True)
    st.caption(f"p 值低於 {level:.5f} 才標示「是」。出現「是」表示應檢查實作或資料，"
               "不代表策略有效。")
    firsts = [m[2] for c in data["checks"] if (m := _TIER_CHECK.fullmatch(c["name"]))]
    if notes := rule_notes(game, firsts):
        st.caption(f"獎級規則表：{notes}。{presumed_note(game, firsts)}")

    st.markdown("**第一區命中數分布（注期）**")
    pmf = cell_pmf(game).sum(axis=1)
    charts.paired_bars([str(x) for x in range(PICK + 1)],
                       {"實際": data["hit_counts"],
                        "隨機期望": [float(data["tickets"] * p) for p in pmf]},
                       "命中數", "注期數", "第一區命中數：實際與隨機期望",
                       counts={"要求期數": outcome["requested"], "判定期數": outcome["judged"]})
    st.table([{"命中數": str(x), "實際": f"{data['hit_counts'][x]:,}",
               "隨機期望": f"{data['tickets'] * pmf[x]:.2f}"} for x in range(PICK + 1)],
             hide_index=True)

    if data["unverified_rule_periods"]:
        st.warning(f"{data['unverified_rule_periods']} 期的獎級規則尚未核實，只計命中數，不計獎級。")
    if data["missing_extra_periods"]:
        st.caption(f"{data['missing_extra_periods']} 期缺特別號／第二區，不計入相關項目。")
    for key, text in (("time_limited", "引擎達到時間上限"), ("refine_limited", "放寬精修達到上限")):
        if data[f"{key}_periods"]:
            st.warning(f"{data[f'{key}_periods']} 期{text}，結果不保證可重現："
                       + "、".join(data[f"{key}_period_ids"]))


def render() -> None:
    """Call only when a data directory is configured."""
    st.info("本頁部分功能尚未完成核證：逐期結果的彙整、比較組數門檻與雲端耗時未驗，結果僅供檢查參考。")
    st.caption("走步法：逐期只用該期之前的資料產生號碼，再與該期開獎比對。"
               "回測用來檢查實作，不是預測能力的證明；開獎與過去無關，任何只看過去資料的"
               "策略，單注中獎機率都與隨機選號相同。不計獎金與報酬。")
    if research_enabled():
        st.caption("本頁回測**不含研究排除**：下一期的研究排除不回填歷史。")
    game = st.radio("彩種", list(GAMES), format_func=GAME_NAMES.__getitem__,
                    horizontal=True, key=init("w_bt_game", "L"))
    data = local_data.current(game)
    if data is None or no_figures(data):
        return
    _body(game, data)
    attribution_line(game)


def _body(game: str, data: local_data.LocalData) -> None:
    st.caption(f"最新{segment_name(data.corroborated_boundaries)} {len(data.draws):,} 期"
               f"（期別 {data.first_period}～{data.last_period}），資料截止 {data.last_date}。")
    corroborated_warning("本段歷史", data.corroborated_boundaries)
    for note in data.notes:
        st.caption(note)
    left, right = st.columns([2, 3], gap="medium")
    with left:
        way = st.radio("回測方式", list(WAYS), format_func=WAYS.__getitem__, horizontal=True,
                       key=init("w_bt_way", "short"))
        unfinished = _unfinished(game, data.history_hash) if way == "long" else None
    if unfinished:
        _locked([d.period for d in data.draws], data.draws, unfinished, left, right)
        return
    with left:
        name = st.radio("策略", list(STRATEGY_NAMES), format_func=STRATEGY_NAMES.__getitem__,
                        horizontal=True, key=init("w_bt_strategy", "engine"))
        settings = _settings(game, name)
    if way == "long":
        _long(game, data, name, settings, left, right)
        return
    with left:
        warmup, stop = _window(game, name, data.draws)
        if name == "engine":
            st.caption(f"引擎每期約需數秒；總時間上限 {TIME_BUDGET_S} 秒（逐期之間檢查）。"
                       "調整設定與檢驗結果請使用不重疊的期間。")

        chosen = (name, settings, warmup, stop, data.history_hash)
        clicked = st.button("執行回測", type="primary", size="large", width="stretch")
    with right:
        if clicked:
            try:
                st.session_state["backtest_result"] = (chosen, run(data.draws, name, settings,
                                                                   warmup, stop))
            except ValueError as exc:
                st.session_state.pop("backtest_result", None)
                st.error("回測無法執行：這組設定不被接受，請到策略選號頁修正後重新產生號碼。")
                st.caption(str(exc))
        _last(game, chosen, data.history_hash)


def _unfinished(game: str, history_hash: str) -> resumable.LongRun | None:
    """This game's unfinished long run, which locks the settings. What the widgets hold now
    is not asked: the run keeps its own settings and range. One that cannot go on, because
    the walk refused it or the data or the code changed, is dropped here and said so."""
    runs = st.session_state.setdefault(LONG_RUNS, {})
    current = runs.get(game)
    if current is None or current.complete:
        return None
    if current.refused:
        del runs[game]
        _refused(current.refused)
        return None
    identity = resumable.run_identity(game, current.strategy, current.settings, current.warmup,
                                      current.stop, history_hash)
    if resumable.review(runs, game, identity, history_hash):
        st.warning(f"先前未完成的長回測（已完成 {current.done:,}／{current.total:,} 期）"
                   "已捨棄：資料或計算程式已改變。")
        return None
    return current


def _batch_note(strategy: str) -> str:
    return (f"每按一次跑一批：最多 {PERIOD_LIMITS[strategy][0]} 期，或超過 {TIME_BUDGET_S} 秒即停"
            "（逐期之間檢查），累積到整段完成。")


def _fixed_rows(current: resumable.LongRun, periods: Sequence[str]) -> list[dict[str, str]]:
    """What was fixed when this run started."""
    settings = current.settings
    rows = [("策略", STRATEGY_NAMES[current.strategy])]
    if current.strategy == "engine":
        source = "selection" if "conditions" in settings else "default"
        rows.append(("引擎條件", SOURCE_NAMES[source]))
    rows += _rule_rows(current.strategy, settings)
    rows += [("每期注數", str(settings["m"])), ("亂數種子", str(settings["seed"])),
             ("起始期別", periods[current.warmup]), ("結束期別", periods[current.stop - 1]),
             ("判定期數", f"{current.total:,}")]
    return [{"項目": k, "值": v} for k, v in rows]


def _ask_discard(current: resumable.LongRun, asking: bool) -> None:
    current.asking = asking


def _discard_run(current: resumable.LongRun) -> None:
    runs = st.session_state.get(LONG_RUNS, {})
    if runs.get(current.game) is current:
        del runs[current.game]


def _discard(current: resumable.LongRun) -> None:
    """The way out of the lock, in two steps: progress is never lost on one press."""
    if not current.asking:
        st.button("捨棄進度並解除鎖定", width="stretch", key="bt_discard",
                  on_click=_ask_discard, args=(current, True))
        return
    st.warning(f"確定捨棄已完成的 {current.done:,}／{current.total:,} 期？捨棄後無法復原，"
               "要再做須從頭計算。")
    st.button("確定捨棄", width="stretch", key="bt_discard_yes",
              on_click=_discard_run, args=(current,))
    st.button("保留進度", width="stretch", key="bt_discard_no",
              on_click=_ask_discard, args=(current, False))


def _refused(why: str) -> None:
    st.error("回測無法執行：這組設定不被接受，請到策略選號頁修正後重新產生號碼。")
    st.caption(why)


def _locked(periods: Sequence[str], draws: Sequence[Draw], current: resumable.LongRun,
            left: Any, right: Any) -> None:
    """An unfinished run: no control that would end it, the next batch and the discard."""
    with left:
        st.info("長回測尚未完成，下列設定已鎖定。在短回測或其他頁面改設定不影響這次長回測。")
        st.table(_fixed_rows(current, periods), hide_index=True)
        if current.strategy == "engine":
            _conditions_table(current.settings)
        st.caption(_batch_note(current.strategy) + "執行中操作畫面會中止本批，已完成的期數保留。")
        # drawn before the batch runs: it stays on screen if the batch fails or is stopped
        clicked = st.button("執行一批", type="primary", size="large", width="stretch",
                            key="bt_batch")
        if clicked:
            current.asking = False
        _discard(current)
        st.caption(LONG_NOTE)
    started, current.start = current.start, False
    with right:
        if clicked or started:
            try:
                _batch(current, draws)
            except ValueError as exc:
                current.refused = str(exc)
                st.rerun()  # unlocked again, with the reason
            if current.complete:
                st.rerun()  # unlocked again, with the report
        _long_state(current, current.identity)


def _long(game: str, data: local_data.LocalData, name: str, settings: dict[str, Any],
          left: Any, right: Any) -> None:
    """No unfinished run of this game: choose the range and start one."""
    periods = [d.period for d in data.draws]
    runs = st.session_state.setdefault(LONG_RUNS, {})
    with left:
        span = period_span((f"w_bt_{game}_first", f"w_bt_{game}_last"), periods, LONG_PRESET)
        identity = (None if span is None else
                    resumable.run_identity(game, name, settings, *span, data.history_hash))
        resumable.review(runs, game, identity, data.history_hash)  # finished, of other data
        current = runs.get(game)
        same = current is not None and current.identity == identity
        if span is not None:
            st.caption(f"判定 {span[1] - span[0]:,} 期。" + _batch_note(name))
        st.caption(LONG_NOTE)
        clicked = st.button("執行一批", type="primary", size="large", width="stretch",
                            key="bt_batch", disabled=span is None or (same and current.complete))
    with right:
        try:
            if clicked:
                runs[game] = resumable.LongRun(game, name, settings, *span, data.history_hash,
                                               (periods[0], periods[-1]), start=True)
                st.rerun()  # the settings are locked before the first period is judged
            _long_state(runs.get(game), identity)
        except ValueError as exc:
            runs.pop(game, None)
            _refused(str(exc))


def _long_state(current: resumable.LongRun | None, identity: str | None) -> None:
    """Progress only until the range is complete; then the report, made once."""
    if current is None:
        st.info("尚未開始。選好期間後按「執行一批」才會計算。")
        return
    if not current.complete:
        st.progress(current.done / current.total,
                    text=f"長回測進度：已完成 {current.done:,}／{current.total:,} 期")
        st.info("整段期間尚未完成；完成前不顯示命中數與檢定。按「執行一批」接續。")
        return
    if current.outcome is None:
        current.outcome = _outcome(current.strategy, current.settings, current.backtest(),
                                   current.total, dict(current.statuses))
    if current.identity != identity:
        st.warning("**依先前設定**　設定已變更；下面是先前完成的長回測，不是目前設定的結果。"
                   "要套用新設定請按「執行一批」。")
    _show(current.strategy, current.outcome)


def _last(game: str, chosen: tuple, history_hash: str) -> None:
    if last := st.session_state.get("backtest_result"):
        used, outcome = last
        if used[1]["game"] != game or used[4] != history_hash:
            return  # another game or other data: nothing of it is shown here
        if used != chosen:
            st.warning("**依先前設定**　設定已變更；下面是上一次執行的結果，不是目前設定的結果。"
                       "要套用新設定請再按一次「執行回測」。")
        _show(used[0], outcome)
    else:
        st.info("尚未執行。調整設定不會自動計算，按「執行回測」才會計算。")

"""T-83: the three strategy presets back-tested over the same periods (research page).

The walk, the exact random baseline and the correction for comparing several settings are
the back-test's own. Periods are judged one at a time for every preset, so a stop for time
leaves all of them with the same periods.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Mapping, Sequence

import streamlit as st

from ..backtest import Backtest, EngineStrategy, walk_forward
from ..backtest.walk import Strategy
from ..domain.games import GAMES
from ..domain.models import Draw
from . import backtest_view, panel
from .limits import DEFAULT_TICKETS, ticket_cap
from .texts import PRESET_NAMES
from .widgets import capped_input, init

PRESETS = ("default", "shape", "random")  # the named presets of the selection page
MOST_PERIODS, PERIODS = 30, 5  # the engine takes seconds per period and preset
VERDICT = "超出隨機範圍"  # (p value, number of checks) in `rows`, a word once it is shown
TIME_BUDGET_S = 300  # checked after every preset has judged a period


def preset_settings(game: str, preset: str, m: int, seed: int) -> dict[str, Any]:
    """What a back-test of one preset fixes before it runs."""
    conditions = panel.preset_conditions(GAMES[game], preset)
    settings = {"game": game, "m": m, "mode": "auto_relax", "h4_disjoint": True, "seed": seed,
                "conditions": {cid: c.to_dict() for cid, c in conditions.items()}}
    if GAMES[game].second_n:
        settings["h6_second_disjoint"] = True
    return settings


def walk_together(game: str, draws: Sequence[Draw], strategies: Mapping[str, Strategy],
                  warmup: int, stop: int, budget_s: float,
                  tick: Callable[[int], None] = lambda _: None) -> dict[str, Backtest]:
    """segment[warmup:stop] for every strategy; all results cover the same periods."""
    results: dict[str, Backtest] = {}
    deadline = time.monotonic() + budget_s
    for t in range(warmup, stop):
        for name, strategy in strategies.items():
            part = walk_forward(game, draws, strategy, warmup=t, stop=t + 1)
            if name in results:
                results[name].periods.extend(part.periods)
            else:
                results[name] = part
        tick(t + 1 - warmup)
        if time.monotonic() > deadline:
            break
    return results


def rows(results: Mapping[str, Backtest], settings: Mapping[str, dict[str, Any]],
         requested: int) -> list[dict[str, Any]]:
    """One row per preset: its first-zone hits against its exact random baseline. A preset
    that made no ticket keeps its row, with nothing to compare. Every row says how many
    periods were asked for and judged; its verdict is left to `judged_now`."""
    judged = [(name, result) for name, result in results.items()
              if any(p.tickets for p in result.periods)]
    configurations = backtest_view.count_runs(
        [("engine", settings[name], result) for name, result in judged])
    out = []
    for name, result in results.items():
        row = {"策略": PRESET_NAMES[name], "要求期數": requested, "判定期數": len(result.periods),
               "沒有號碼": len(result.periods), "注期數": 0, "第一區命中總數": "—",
               "隨機期望": "—", "p 值": "—", VERDICT: "—",
               # from the walk itself: a preset may have no ticket because of the limit
               "達時間上限期別": "、".join(result.time_limited_periods),
               "精修達上限期別": "、".join(result.refine_limited_periods)}
        if any(p.tickets for p in result.periods):
            report = backtest_view.assess(result, settings[name], configurations,
                                          h4=True, h6=True)
            hits = report["checks"][0]  # baseline.compare lists the first-zone total first
            row.update({"沒有號碼": report["periods_without_tickets"],
                        "注期數": report["tickets"], "第一區命中總數": str(hits["observed"]),
                        "隨機期望": f"{hits['expected']:.2f}",
                        "p 值": f"{hits['p_value']:.4f}",
                        VERDICT: (hits["p_value"], len(report["checks"]))})
        out.append(row)
    return out


def judged_now(table: list[dict[str, Any]], configurations: int) -> list[dict[str, Any]]:
    """The rows with their verdicts against `configurations` settings."""
    return [row if isinstance(row[VERDICT], str) else
            {**row, VERDICT: backtest_view.verdict(*row[VERDICT], configurations)}
            for row in table]


def span(results: Mapping[str, Backtest]) -> tuple[str, str] | None:
    """(what was judged, history hash), the same for every preset; None before any period."""
    result = next((r for r in results.values() if r.periods), None)
    if result is None:
        return None
    first, last = result.periods[0].period, result.periods[-1].period
    return (f"判定期別 {first}～{last}（{len(result.periods)} 期），之前有 {result.warmup:,} 期"
            "可作歷史；每期只讀取該期之前的資料。", result.history_hash)


def _show(table: list[dict[str, Any]], judged_span: tuple[str, str] | None,
          count: int) -> None:
    if judged_span:
        st.caption(judged_span[0])
    st.dataframe(judged_now(table, backtest_view.compared()), hide_index=True, height="content")
    if any(row["達時間上限期別"] or row["精修達上限期別"] for row in table):
        st.warning("表中列有期別的策略，該期達到引擎時間或放寬精修上限，結果不保證可重現。")
    if judged_span:
        st.markdown("**歷史雜湊 history_hash**")
        st.code(judged_span[1], language=None, wrap_lines=True)
    judged = min(row["判定期數"] for row in table)
    if judged < count:
        st.warning(f"達到總時間上限 {TIME_BUDGET_S} 秒，只完成 {count} 期中較早的 {judged} 期。")
    st.caption("顯著水準已除以檢定數（含本工作階段至今比較過的其他設定）。「是」表示應檢查實作或資料，"
               "不代表策略有效。")


def render(game: str, draws: Sequence[Draw], held: dict[str, Any] | None = None) -> None:
    """`held` keeps the last table of each game over reruns (research_view.STATE)."""
    held = {} if held is None else held
    st.subheader("多策略比較")
    st.caption("三個策略預設在同一段期間走步回測（每期只讀之前的資料），各自對照精確的隨機基準。"
               "期數少時差異多半只是抽樣波動；這不是預測能力的證明。"
               "本比較**不含研究排除**，下一期的研究排除不回填歷史。")
    if not draws:
        st.caption("需要歷史資料。")
        return
    cap = ticket_cap(GAMES[game], True, True)
    m = capped_input("每期注數", f"每期注數（上限 {cap}）", 1, cap,
                     init(f"w_cmp_{game}_m", min(DEFAULT_TICKETS, cap)))
    most = min(MOST_PERIODS, len(draws))
    count = capped_input("判定期數", f"判定期數（最近；上限 {most}）", 1, most,
                         init(f"w_cmp_{game}_periods", min(PERIODS, most)))
    seed = capped_input("亂數種子", "亂數種子", 0, 2**32 - 1, init("w_cmp_seed", 1))
    name = f"{game} 比較"
    if st.button("比較策略", width="stretch", key="research_compare_run"):
        held.pop(name, None)  # a run that fails must not leave the old table as its result
        _compare(game, draws, (m, count, seed), held, name)
    last = held.get(name)
    if last is None or last[0] != tuple(draws):
        return  # none yet, or of other data: nothing of it is shown
    _, used, table, judged_span = last
    if used != (m, count, seed):
        st.warning(f"**依先前設定**　設定已變更；下面是每期 {used[0]} 注、判定 {used[1]} 期、"
                   f"種子 {used[2]} 的結果。要套用新設定請再按一次「比較策略」。")
    _show(table, judged_span, used[1])


def _compare(game: str, draws: Sequence[Draw], chosen: tuple[int, int, int],
             held: dict[str, Any], name: str) -> None:
    m, count, seed = chosen
    settings = {preset: preset_settings(game, preset, m, seed) for preset in PRESETS}
    bar = st.progress(0.0, text="回測中……")
    try:
        results = walk_together(
            game, draws, {preset: EngineStrategy(settings[preset]) for preset in PRESETS},
            len(draws) - count, len(draws), TIME_BUDGET_S,
            lambda done: bar.progress(done / count, text=f"回測中……已完成 {done}／{count} 期"))
        table = rows(results, settings, count)
    except ValueError as exc:
        st.error("比較無法執行。")
        st.caption(str(exc))
        return
    finally:
        bar.empty()
    if not table:
        st.info("判定期間內沒有產生任何號碼，無法比較。")
        return
    held[name] = (tuple(draws), chosen, table, span(results))

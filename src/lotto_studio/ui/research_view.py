"""T-83: history figures of the exclusion rules (ARCHITECTURE 6). Off by default.

Descriptive only: nothing here changes a selection or switches a rule on. The page is
offered only when LOTTO_RESEARCH=1 (SPEC 10: enabled after the basic features are).
It reads the latest verified segment, the same history the back-test uses. A result stays
on the page over reruns, in this session only; one made with other settings says so.

Ratings are shown after re-verification (ARCHITECTURE 6.5, backtest.reverify): an item that
reached the line of 6.4 over the periods after its registration, however few (T-171), reads
已淘汰 and is not recommended.
Those periods may lie in any verified segment, so all are read once something is registered.
The other figures of a row stay those of the latest segment, and no progress file holds any
of this.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Container, Mapping, Sequence

import numpy as np
import streamlit as st

from ..backtest import (condition_ratio, exclusion, incremental, metrics, research_state,
                        reverify)
from ..domain.conditions import CONDITION_IDS
from ..domain.games import GAMES, PICK
from ..domain.models import Draw
from ..engine.context import S07_MIN_PERIODS
from . import compare_view, local_data
from .attribution import attribution_line
from .main_stats_view import data_problem
from .pages import RESEARCH_FLAG as FLAG, RESEARCH_PAGE as PAGE, research_enabled as enabled  # noqa: F401
from .texts import (CONDITIONS, GAME_NAMES, NO_DATA, NOT_ENABLED, PROGRESS_DOWNLOAD_HINT,
                    segment_name)
from .widgets import capped_input, corroborated_warning, init

HALF = (("X04", (3,)), ("X07", (5,)))  # ARCHITECTURE 6.2: must say so
DEFAULT_TICKETS = 5
STATE = "research_state"  # totals and results; holds draws: remote._drop() removes it
BLOCK = 100  # periods between two saves of the condition totals
# S13 counts every combination in every period: minutes of work, left to research_check
RATED = tuple(cid for cid in CONDITION_IDS if cid != "S13")
Kept = condition_ratio.Kept
Parts = Sequence[Sequence[Draw]]  # verified segments, oldest first
Later = Mapping[Any, Sequence[str]]  # rule or condition -> ratings of its re-verifications
Rated = tuple[str, int]  # rating, triggered periods it rests on


def describe(rule: exclusion.Rule) -> str:
    a = tuple(f"{x:g}" for x in rule.args)
    words = {
        "X01": "連續開出 {0} 期以上", "X02": "近 {0} 期開出 {1} 次以上", "X03": "上期開出號",
        "X04": "上期鄰號（距離 {0} 內）", "X05": "近 {0} 期最常開出的 {1} 個",
        "X06": "遺漏超過尾端機率 {0}", "X07": "遺漏 {0} 期以上", "X09": "上期特別號",
        "X10": "三種期間熱號中至少 {0} 種入榜",
    }
    text = f"{rule.code}　" + words[rule.code].format(*a)
    return text + "（平均排掉約一半號碼）" if (rule.code, rule.args) in HALF else text


def effect(game: str, rating: str, k: np.ndarray) -> str:
    """For 未見超出隨機: how strong an effect these periods could have shown (6.5)."""
    if rating != exclusion.NOT_BEYOND_CHANCE:
        return "—"
    theta = metrics.detectable(game, k)
    return (f"連 {min(exclusion.THETAS):g} 都測不出" if theta is None
            else f"約可測出 {theta:g} 以下")


def shares_of(game: str, cid: str, draws: Sequence[Draw],
              found: exclusion.Finding) -> np.ndarray:
    """pi of the periods that told a filter condition something. Only S07's moves with the
    history (how many numbers are missing, the X07 mask of the same window); the others mark
    as many numbers every period, so the mean of the kept totals is each period's pi."""
    if cid != "S07":
        return np.full(found.triggers, found.retention_base)
    params = condition_ratio.request_for(game).conditions[cid].params
    rule = exclusion.Rule("X07", (params["theta"],))
    judged = max(S07_MIN_PERIODS, params["theta"])  # as context.data_gaps
    marked = exclusion.excluded(game, rule, draws)[judged:].sum(axis=1)
    return np.array([condition_ratio.share_of(GAMES[game].n, int(k), params["range"])
                     for k in marked])


def condition_effect(game: str, cid: str, draws: Sequence[Draw],
                     found: exclusion.Finding) -> str:
    """`effect` for a condition (6.6). S01 has one registered weighting, no ladder."""
    if found.rating != exclusion.NOT_BEYOND_CHANCE:
        return "—"
    if cid == "S01":
        return "不適用"
    phi = metrics.detectable_ratio(shares_of(game, cid, draws, found))
    return (f"連 {max(condition_ratio.PHIS):g} 都測不出" if phi is None
            else f"約可測出 {phi:g} 以上")


def _percent(value: float | None) -> str:
    return "—" if value is None else f"{value:.2%}"


def later_ratings(game: str, parts: Parts, items: Container[Any]) -> Later:
    """What the registered re-verifications of `items` rate over `parts`, the whole history.
    Empty while nothing is registered."""
    out: dict[Any, list[str]] = {}
    for got in reverify.review(game, parts, reverify.REGISTERED, items):
        out.setdefault(got.entry.item, []).append(got.finding.rating)
    return out


def demoted_note(names: Sequence[str]) -> str:
    """Why these rows read 已淘汰 whatever their other figures; "" if there is none."""
    if not names:
        return ""
    return ("重新驗證（只看登錄日之後的期別）達淘汰線，撤回推薦、改列「已淘汰」："
            + "；".join(names)
            + f"。達線即撤回，不必滿 {exclusion.MIN_TRIGGERS} 觸發期（此下限仍適用於「證據成立」）。"
            "該列其他數字仍是最新一段歷史的累積。")


def _fallen(later: Later) -> list[Any]:
    return [item for item, ratings in later.items() if exclusion.RETIRED in ratings]


def rows(game: str, draws: Sequence[Draw], m: int = 1,
         state: incremental.State | None = None,
         later: Later | None = None) -> tuple[list[dict[str, Any]], incremental.State]:
    """One row per registered rule over a gap-free history, for m tickets. Pass back the
    returned state: only periods it does not cover are computed again. `later` demotes."""
    state = incremental.with_relaxation(incremental.update(state, game, draws), m)
    seen = exclusion.appearances(game, draws)
    rules = exclusion.registered(game)
    masks = list(zip(rules, state.masks))
    relaxed, _ = metrics.relaxation_shares(rules, state.masks, state.dropped[m])
    out = []
    for rule, mask in masks:
        h, k = exclusion.outcome(mask, seen)
        found = exclusion.assess(game, h, k)
        figures = metrics.measure(game, h, k, m=m)
        rating = reverify.standing(found.rating, (later or {}).get(rule, ()))
        out.append({
            "排除規則": describe(rule), "觸發期數": found.triggers, "評級": rating,
            "可偵測效果": effect(game, rating, k),
            "平均排除": f"{k[k > 0].mean():.1f}" if found.triggers else "—",
            "誤排率": _percent(figures.mistaken), "完整保留": _percent(found.retention),
            "保留基準": _percent(found.retention_base),
            "隨機一注中3以上": _percent(figures.hit),
            f"容得下{m}注": _percent(figures.room), "併用放寬": _percent(relaxed[rule]),
        })
    return out, state


def rule_ratings(game: str, parts: Parts, state: incremental.State | None = None
                 ) -> tuple[dict[exclusion.Rule, Rated], incremental.State]:
    """The rating `rows` shows for each registered rule and the triggered periods behind it,
    without its other figures: over the latest segment parts[-1], demoted by re-verification
    over all of `parts`. State as `rows`."""
    state = incremental.update(state, game, parts[-1])
    seen = exclusion.appearances(game, parts[-1])
    rules = exclusion.registered(game)
    later = later_ratings(game, parts, rules)
    out = {}
    for rule, mask in zip(rules, state.masks):
        found = exclusion.assess(game, *exclusion.outcome(mask, seen))
        out[rule] = (reverify.standing(found.rating, later.get(rule, ())), found.triggers)
    return out, state


def held_ratings(game: str, parts: Parts) -> dict[exclusion.Rule, Rated] | None:
    """The ratings this session has worked out for exactly this history, else None."""
    got = st.session_state.get(STATE, {}).get(f"{game} 評級")
    return got[1] if got and got[0] == parts else None


def ratings_of(game: str, parts: Parts) -> dict[exclusion.Rule, Rated]:
    """held_ratings, else worked out now and kept with the page's other state (it holds
    draws, so it is dropped with it). The masks are the ones `rows` keeps, so a new period
    costs only that period's rows."""
    if (ratings := held_ratings(game, parts)) is None:
        held = st.session_state.setdefault(STATE, {})
        ratings, held[game] = rule_ratings(game, parts, held.get(game))
        held[f"{game} 評級"] = (parts, ratings)
    return ratings


def condition_rows(game: str, draws: Sequence[Draw], kept: Kept | None = None,
                   later: Later | None = None) -> tuple[list[dict[str, Any]], Kept]:
    """One row per condition (registered parameters) over a gap-free history. Pass back the
    returned totals: only the periods after the ones they cover are computed. `later`
    demotes the rating shown, never the totals."""
    running, held = condition_ratio.go_on(game, draws, RATED, kept)
    out = []
    for cid in RATED:
        found = running[cid].finding()
        rating = reverify.standing(found.rating, (later or {}).get(cid, ()))
        out.append({"條件": _condition_name(cid), "可判期數": found.triggers,
                    "評級": rating,
                    "可偵測效果": ("—" if rating != found.rating else
                              condition_effect(game, cid, draws, found)),
                    "通過率": _percent(found.success),
                    "保留基準": _percent(found.retention_base)})
    return out, held


def _condition_name(cid: str) -> str:
    return f"{cid}　{CONDITIONS[cid][0]}"


def block_ends(done: int, total: int) -> list[int]:
    """Where each block of a run from `done` periods ends; always at least one, at `total`."""
    return [*range(done + BLOCK, total, BLOCK), total]


def count_conditions(game: str, draws: Sequence[Draw], kept: Kept | None,
                     keep: Callable[[Kept], None], tick: Callable[[int], None] = lambda _: None,
                     budget_s: float = compare_view.TIME_BUDGET_S) -> Kept:
    """condition_ratio.go_on block by block, which changes no bit of the totals. `keep` gets
    each block's totals before `tick` hears of them, so a run stopped by a rerun or by the
    time budget goes on from the last whole block."""
    deadline = time.monotonic() + budget_s
    for end in block_ends(len(kept[0]) if kept else 0, len(draws)):
        _, kept = condition_ratio.go_on(game, draws[:end], RATED, kept)
        keep(kept)
        tick(end)
        if time.monotonic() > deadline:
            break
    return kept


def recommendation(rated: Sequence[tuple[str, str]]) -> str:
    """ARCHITECTURE 6.5: only (name, rating) pairs rated 證據成立 are recommended."""
    named = [name for name, rating in rated if rating == exclusion.SUPPORTED]
    chosen = "；".join(named) if named else "不啟用（沒有排除規則目前列為「證據成立」）"
    return f"**參數推薦**：{chosen}。只供參考，不會自動啟用。"


def _conditions(game: str, draws: Sequence[Draw], earlier: Parts = ()) -> None:
    st.subheader("條件歷史評級")
    st.caption("各條件用預設參數；S13 逐期要列舉全部組合，這裡不計算。通過率是實際開獎符合條件的"
               "期數比例，保留基準是公平開獎下應有的比例；S01 是加權，不列比例。評級只描述歷史。")
    upload = st.file_uploader("研究進度檔（選用：上次下載的檔案，只含累計值、不含開獎號碼）",
                              type=["json"], max_upload_size=1, key=f"research_file_{game}")
    draws = tuple(draws)
    held = st.session_state.setdefault(STATE, {})
    name, spent = f"{game} 條件", f"{game} 條件耗時"
    before = held.get(name)
    if before is not None and draws[:len(before[0])] != before[0]:
        before = None  # of other data: nothing of it is shown or continued
        del held[name]
    if st.button("計算條件評級", width="stretch", key="research_conditions_run"):
        if upload is not None:
            try:
                loaded = research_state.load(upload.getvalue(), game, RATED, draws)
            except research_state.Rejected as exc:
                st.warning(f"進度檔未採用：{exc}。")
            else:  # this session's own totals win unless the file covers more periods
                if before is None or len(loaded[0]) > len(before[0]):
                    before = loaded
        start, started = len(before[0]) if before else 0, time.monotonic()
        bar = st.progress(0.0, text="計算中……")

        def keep(kept: Kept) -> None:
            held[name], held[spent] = kept, (len(kept[0]) - start, time.monotonic() - started)

        count_conditions(game, draws, before, keep, lambda done: bar.progress(
            done / max(len(draws), 1), text=f"計算中……已完成 {done:,}／{len(draws):,} 期"))
        bar.empty()
    if (kept := held.get(name)) is None:
        return
    if (done := len(kept[0])) < len(draws):
        st.progress(done / len(draws), text=f"條件評級進度：已完成 {done:,}／{len(draws):,} 期")
        st.info("整段歷史尚未完成；完成前不顯示評級。按「計算條件評級」接續。")
    else:
        computed, seconds = held[spent]
        later = later_ratings(game, (*earlier, draws), RATED)
        st.dataframe(condition_rows(game, draws, kept, later)[0], hide_index=True)
        if note := demoted_note([_condition_name(cid) for cid in _fallen(later)]):
            st.caption(note)
        st.caption(f"本次計算 {computed:,} 期，耗時 {seconds:.1f} 秒。"
                   "「證據成立」門檻已扣除同時檢定多組；評級不保證未來。")
        st.markdown(
            "- **未見超出隨機**不等於已證明條件無效。「可偵測效果」是勝算比：實際開獎符合條件的勝算是"
            "公平開獎的幾倍，越接近 1 越弱、越難測出（約 80% 把握）。S01 是加權、只登錄一組權重，"
            "不適用。\n"
            "- **已淘汰**表示實際開獎符合該條件的勝算放大達不到 1.25 倍，會蓋過「證據成立」；"
            "S01 是加權，淘汰只否定登錄的這一組權重。")
    st.download_button("下載研究進度", research_state.dump(game, kept),
                       f"lotto_research_{game}.json", "application/json", on_click="ignore")
    st.caption(f"{PROGRESS_DOWNLOAD_HINT}\n\n"
               "伺服器不保存進度。下次上傳此檔，只計算新增期別；既有期別有任何更正或程式更新，"
               "檔案即不採用、整段重算。排除規則不存檔，每次重新計算。")


def render() -> None:
    st.header(PAGE)
    st.caption("只描述歷史：不影響選號、不啟用任何排除，也不改變任何一注的中獎機率。")
    if not local_data.configured():
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。")
        return
    game = st.radio("彩種", list(GAMES), format_func=GAME_NAMES.__getitem__, horizontal=True,
                    key=init("w_research_game", next(iter(GAMES))))
    data = local_data.current(
        game, every_segment=any(entry.game == game for entry in reverify.REGISTERED))
    if data is None or data.problem:
        if data is not None:
            data_problem(data)
        return
    if not data.draws:
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。")
        return
    st.caption(f"最新{segment_name(data.corroborated_boundaries)} {len(data.draws):,} 期"
               f"（期別 {data.first_period}～{data.last_period}），資料截止 {data.last_date}。")
    corroborated_warning("本段歷史", data.corroborated_boundaries)
    for note in data.notes:
        st.caption(note)
    _rules(game, data.draws, data.earlier)
    _conditions(game, data.draws, data.earlier)
    compare_view.render(game, data.draws, st.session_state.setdefault(STATE, {}))
    attribution_line(game)


def _rules(game: str, draws: Sequence[Draw], earlier: Parts = ()) -> None:
    parts = (*earlier, tuple(draws))
    m = capped_input("注數", "注數（看容不容得下、要不要放寬）", 1, GAMES[game].n // PICK,
                     init(f"w_research_m_{game}", DEFAULT_TICKETS))
    if st.button("計算排除規則研究", type="primary", size="large", width="stretch"):
        with st.spinner("計算中"):  # kept in this session only; new periods are added to it
            held = st.session_state.setdefault(STATE, {})
            later = later_ratings(game, parts, exclusion.registered(game))
            table, held[game] = rows(game, draws, m, held.get(game), later)
            note = demoted_note([describe(rule) for rule in _fallen(later)])
            held[f"{game} 規則表"] = (parts, m, table, note)
    last = st.session_state.get(STATE, {}).get(f"{game} 規則表")
    if last is None or last[0] != parts:
        return  # none yet, or of other data: nothing of it is shown
    _, used, table, note = last
    if used != m:
        st.warning(f"**依先前設定**　注數已變更；下面是 {used} 注的結果。"
                   "要套用新注數請再按一次「計算排除規則研究」。")
    st.markdown(recommendation([(row["排除規則"], row["評級"]) for row in table]))
    st.dataframe(table, hide_index=True)
    if note:
        st.caption(note)
    st.caption(f"公平開獎基準：誤排率 {_percent(PICK / GAMES[game].n)}、"
               f"中 3 以上 {_percent(metrics.hit_baseline(game))}。"
               "「證據成立」門檻已扣除同時檢定多條規則；評級只說明歷史，不保證未來。")
    st.markdown(
        "- **未見超出隨機**不等於已證明無效。「可偵測效果」是勝算比：被排除號碼開出的勝算是平常的幾倍，"
        "越接近 1 效果越弱、越難測出（約 80% 把握）。\n"
        "- **已淘汰**只表示少開出的程度達不到勝算比 0.8；它會蓋過「證據成立」。\n"
        "- **隨機一注中3以上**：每期從沒被排除的號碼隨機取一注、中第一區 3 碼以上的精確機率，"
        "再對歷史期數平均；不是套用規則後的中獎機率預測。\n"
        f"- **容得下{used}注**：單用該規則時仍排得出不重複號碼的期數比例。"
        "**併用放寬**：全部規則一起用時，該規則必須讓步的比例。")

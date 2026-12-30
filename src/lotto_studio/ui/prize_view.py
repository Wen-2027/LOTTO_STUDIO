"""Prize check page.

One draw: typed by the user, never prefilled or fetched. Batch: the periods of the
user's own local data (batch_view).
"""
from __future__ import annotations

import streamlit as st

from ..domain.games import GAMES, PICK
from ..domain.prizes import prize_table
from . import batch_view, records_view
from .prize import (BONUS_NOTE, EXTRA_NAMES, PERIOD_FORMAT, draw_problem, match, presumed_note,
                    read_period, rule_note, tier_labels, unverified_reason)
from .texts import GAME_NAMES, USER_INPUT
from .widgets import capped_input, init

PAGE_SIZE = 50
MODES = {"single": "單期（自行輸入開獎號碼）", "batch": "批次（依歷史期別）"}


def _draw_input() -> tuple[str, list[int], int | None, str]:
    st.subheader(f"當期開獎號碼（{USER_INPUT}）")
    st.caption("這裡的開獎號碼不代填；請自行查詢官方公告後輸入。")
    game = st.radio("彩種", list(GAMES), format_func=GAME_NAMES.__getitem__,
                    horizontal=True, key="w_prize_game")
    spec = GAMES[game]
    main = st.multiselect(f"開獎第一區號碼（{USER_INPUT}，{PICK} 個）", list(range(1, spec.n + 1)),
                          key=f"w_prize_{game}_main", max_selections=PICK,
                          placeholder=f"請選入 {PICK} 個號碼")
    extra = st.selectbox(f"開獎{EXTRA_NAMES[game]}（{USER_INPUT}）",
                         list(range(1, spec.extra_n + 1)), index=None,
                         key=f"w_prize_{game}_extra", placeholder="請選擇")
    period = st.text_input(f"開獎期別（選填，{USER_INPUT}）", key=f"w_prize_{game}_period",
                           max_chars=20, help=f"{PERIOD_FORMAT}。填了才能判斷獎級；本工具不代填。")
    if problem := read_period(period)[1]:
        st.error(problem)
    return game, sorted(main), extra, period


def _page_slice(total: int) -> slice:
    """Rows of the chosen page, so that a full session does not make one huge page."""
    pages = max(1, -(-total // PAGE_SIZE))
    if pages == 1:
        return slice(0, total)
    page = capped_input("頁次", f"頁次（共 {pages} 頁，每頁 {PAGE_SIZE} 注）", 1, pages,
                        init("w_prize_page", 1))
    return slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)


def _tier_note(game: str, period: str, reason: str | None) -> None:
    """Which table the tier column comes from, or why there is none."""
    if reason is not None:
        st.warning(f"獎級未核實，只列命中情形。原因：{reason}")
        return
    table = prize_table(game, period.strip())
    assert table is not None
    links = "、".join(f"[公告 {i}]({url})" for i, url in enumerate(table.sources, 1))
    st.info(f"獎級依期別 {period.strip()} 適用的規則表（{rule_note(table)}）。"
            f"來源：{links}。{presumed_note(game, [table.first_period])}")


def _results(game: str, main: list[int], extra: int | None, period: str) -> None:
    st.subheader("對獎結果")
    rows = records_view.records()
    mine = [r for r in rows if r["game"] == game]
    if not mine:
        st.info(f"目前沒有可對的{GAME_NAMES[game]}紀錄。請在策略選號頁「存入我的紀錄」，或在下方匯入。")
        return
    if problem := draw_problem(game, main, extra):
        st.info(problem)
        return
    hits, bonus = match(game, mine, main, extra)
    bonus_column = "含特別號" if game == "L" else "第二區命中"
    others = len(rows) - len(mine)
    drawn = " ".join(f"{x:02d}" for x in main)
    st.caption(f"以{USER_INPUT}的號碼比對：{drawn}，{EXTRA_NAMES[game]} {extra:02d}。"
               f"共 {len(mine)} 注" + (f"；另有 {others} 筆其他彩種紀錄未比對。" if others else "。"))
    reason = unverified_reason(game, period)
    _tier_note(game, period, reason)
    shown = _page_slice(len(mine))
    tiers = tier_labels(game, period, hits[shown], bonus[shown])
    table = []
    for index, record, hit, extra_hit, tier in zip(range(shown.start + 1, len(mine) + 1),
                                                   mine[shown], hits[shown], bonus[shown], tiers):
        numbers = " ".join(f"{x:02d}" for x in record["main"])
        if record["second"] is not None:
            numbers += f"｜第二區 {record['second']:02d}"
        table.append({"注": index, "號碼": numbers, "第一區命中": hit,
                      bonus_column: "是" if extra_hit else "否", "獎級": tier})
    st.table(table, hide_index=True)
    st.caption("本工具不核對你輸入的期別與號碼是否相符；兌獎請以發行機構公告為準。")
    if game == "L":
        st.caption(BONUS_NOTE)


def render() -> tuple[str, ...]:
    """Returns the games whose draws are on the page, for the caller to attribute."""
    shown: tuple[str, ...] = ()
    st.header("歷史對獎")
    mode = st.radio("對獎方式", list(MODES), format_func=MODES.__getitem__, horizontal=True,
                    key=init("w_prize_mode", "single"))
    if mode == "batch":
        shown = batch_view.render()
    else:
        left, right = st.columns([2, 3], gap="medium")
        with left:
            entered = _draw_input()
        with right:
            _results(*entered)
    st.divider()
    records_view.render_import()
    return shown

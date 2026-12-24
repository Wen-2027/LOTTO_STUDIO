"""Prize check page: the draw is typed by the user, never prefilled or fetched."""
from __future__ import annotations

import streamlit as st

from ..domain.games import GAMES, PICK
from . import records_view
from .prize import EXTRA_NAMES, TIER_UNVERIFIED, draw_problem, match
from .texts import GAME_NAMES, USER_INPUT

PAGE_SIZE = 50


def _draw_input() -> tuple[str, list[int], int | None]:
    st.subheader(f"當期開獎號碼（{USER_INPUT}）")
    st.caption("本工具沒有通過品質檢查的開獎資料，也不會代填；請自行查詢官方公告後輸入。")
    game = st.radio("彩種", list(GAMES), format_func=GAME_NAMES.__getitem__,
                    horizontal=True, key="w_prize_game")
    spec = GAMES[game]
    main = st.multiselect(f"開獎第一區號碼（{USER_INPUT}，{PICK} 個）", list(range(1, spec.n + 1)),
                          key=f"w_prize_{game}_main", max_selections=PICK,
                          placeholder=f"請選入 {PICK} 個號碼")
    extra = st.selectbox(f"開獎{EXTRA_NAMES[game]}（{USER_INPUT}）",
                         list(range(1, spec.extra_n + 1)), index=None,
                         key=f"w_prize_{game}_extra", placeholder="請選擇")
    return game, sorted(main), extra


def _page_slice(total: int) -> slice:
    """Rows of the chosen page, so that a full session does not make one huge page."""
    pages = max(1, -(-total // PAGE_SIZE))
    if pages == 1:
        return slice(0, total)
    if st.session_state.get("w_prize_page", 1) > pages:  # fewer records than before
        st.session_state["w_prize_page"] = pages
    page = int(st.number_input(f"頁次（共 {pages} 頁，每頁 {PAGE_SIZE} 注）", 1, pages,
                               step=1, key="w_prize_page"))
    return slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)


def _results(game: str, main: list[int], extra: int | None) -> None:
    st.subheader("對獎結果")
    rows = records_view.records()
    mine = [r for r in rows if r["game"] == game]
    if not mine:
        st.info(f"目前沒有可對的{GAME_NAMES[game]}紀錄。請在選號頁「存入我的紀錄」，或在下方匯入。")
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
    shown = _page_slice(len(mine))
    table = []
    for index, record, hit, extra_hit in zip(range(shown.start + 1, len(mine) + 1),
                                             mine[shown], hits[shown], bonus[shown]):
        numbers = " ".join(f"{x:02d}" for x in record["main"])
        if record["second"] is not None:
            numbers += f"｜第二區 {record['second']:02d}"
        table.append({"注": index, "號碼": numbers, "第一區命中": hit,
                      bonus_column: "是" if extra_hit else "否", "獎級": TIER_UNVERIFIED})
    st.table(table, hide_index=True)
    st.caption("獎級規則尚未對照官方原文完成查證，本頁只列命中情形；兌獎請以發行機構公告為準。")


def render() -> None:
    st.header("對獎")
    _results(*_draw_input())
    st.divider()
    records_view.render_import()

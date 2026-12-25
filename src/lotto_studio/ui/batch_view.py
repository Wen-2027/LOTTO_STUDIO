"""Batch prize check against historical periods (T-54).

The periods are the latest verified continuous segment that local_data hands over.
Records and results stay in the session: nothing is cached, written or offered for
download (the results hold draw numbers, which are not redistributed, SPEC 8.4).
"""
from __future__ import annotations

import streamlit as st

from ..domain.games import GAMES
from .attribution import attribution_line
from . import local_data, records_view
from .batch_prize import Batch, compare
from .main_stats_view import data_problem
from .prize import EXTRA_NAMES, TIER_UNVERIFIED, rule_notes
from .records import Record
from .texts import GAME_NAMES, NO_DATA, NOT_ENABLED, segment_name
from .widgets import corroborated_warning, init

DEFAULT_SPAN = 100  # periods preselected, newest
DEFAULT_MINIMUM = 3
PAGE_SIZE = 50


def _span(game: str, data: local_data.LocalData) -> tuple[int, int] | None:
    """[start, stop) of the chosen periods inside the segment, or None: not a range."""
    periods = [d.period for d in data.draws]
    keys = f"w_batch_{game}_from", f"w_batch_{game}_to"
    presets = periods[-min(DEFAULT_SPAN, len(periods))], periods[-1]
    for key, preset in zip(keys, presets):
        if st.session_state.get(key, preset) not in periods:  # the data changed
            del st.session_state[key]
        init(key, preset)
    first = st.selectbox("起始期別", periods[::-1], key=keys[0])
    last = st.selectbox("結束期別", periods[::-1], key=keys[1])
    start, stop = periods.index(first), periods.index(last) + 1
    if start >= stop:
        st.error("起始期別晚於結束期別，請重新選擇。")
        return None
    return start, stop


def _summary(result: Batch, bonus_name: str) -> None:
    verified, unverified, missing = result.period_counts()
    tickets = result.hits.shape[0]
    st.markdown("**命中情形（注期數：每一注與每一期各算一次）**")
    counts = result.hit_counts()
    table = []
    for hits, (yes, no, unknown) in enumerate(counts):
        row = {"第一區命中": str(hits), f"{bonus_name}命中": f"{yes:,}",
               f"{bonus_name}未中": f"{no:,}"}
        if missing:
            row[f"缺{bonus_name}資料"] = f"{unknown:,}"
        table.append(row)
    st.table(table, hide_index=True)
    st.caption(f"共 {tickets:,} 注 × {len(result.draws):,} 期＝{result.hits.size:,} 注期。")

    st.markdown("**獎級（僅規則已核實的期別）**")
    if unverified:
        st.warning(f"{unverified:,} 期{TIER_UNVERIFIED}，只列命中情形，不判獎級。")
    if missing:
        st.warning(f"{missing:,} 期的開獎資料缺{bonus_name}，不判獎級。")
    if not verified:
        st.info("所選期間沒有可判獎級的期別。")
        return
    tiers = result.tier_counts()
    st.table([{"規則表起始期別": first, "獎級": name, "注期數": f"{count:,}"}
              for first, name, count in tiers], hide_index=True)
    st.caption(f"規則表：{rule_notes(result.game, (first for first, _, _ in tiers))}。")
    st.caption(f"可判獎級 {verified:,} 期；各期依其適用的規則表。只看命中條件，不含獎金。")


def _page_slice(total: int) -> slice:
    pages = max(1, -(-total // PAGE_SIZE))
    if pages == 1:
        return slice(0, total)
    if st.session_state.get("w_batch_page", 1) > pages:  # fewer rows than before
        st.session_state["w_batch_page"] = pages
    page = int(st.number_input(f"明細頁次（共 {pages:,} 頁，每頁 {PAGE_SIZE} 列）", 1, pages,
                               step=1, key="w_batch_page"))
    return slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)


def _detail(result: Batch, records: list[Record], bonus_name: str) -> None:
    st.markdown("**明細**")
    minimum = st.selectbox("列出第一區命中至少幾個的注期", range(1, 7),
                           key=init("w_batch_minimum", DEFAULT_MINIMUM))
    st.caption("已判定有獎級的注期一律列出。「注」是該彩種紀錄的順序。")
    positions = result.matches(minimum)
    if not len(positions):
        st.info("所選期間沒有符合的注期。")
        return
    st.caption(f"符合 {len(positions):,} 列，最新的期別在前。")
    table = []
    for draw, ticket, hits, extra, tier in result.rows(positions[_page_slice(len(positions))]):
        record = records[ticket]
        numbers = " ".join(f"{x:02d}" for x in record["main"])
        if record["second"] is not None:
            numbers += f"｜第二區 {record['second']:02d}"
        drawn = " ".join(f"{x:02d}" for x in draw.main)
        if draw.extra is not None:
            drawn += f"｜{EXTRA_NAMES[result.game]} {draw.extra:02d}"
        table.append({"期別": draw.period, "開獎日期": draw.date, "開獎號碼": drawn,
                      "注": ticket + 1, "號碼": numbers, "第一區命中": hits,
                      bonus_name: extra, "獎級": tier})
    st.table(table, hide_index=True)


def render() -> None:
    if not local_data.configured():
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。")
        return
    st.caption("把本次工作階段的紀錄號碼與過去各期逐一比對。這不代表當時有投注，也不代表之後的"
               "開獎結果；紀錄可能是參考過這些期別的資料產生的，所以這不是回測，不能用來評估選號"
               "方法。不計獎金與報酬。")
    game = st.radio("彩種", list(GAMES), format_func=GAME_NAMES.__getitem__,
                    horizontal=True, key=init("w_batch_game", "L"))
    data = local_data.current(game)
    if data is None:
        return
    if data.problem:
        data_problem(data)
        return
    if not data.draws:
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。")
        return
    _body(game, data)
    attribution_line(game)


def _body(game: str, data: local_data.LocalData) -> None:
    st.caption(f"可比對範圍：最新{segment_name(data.corroborated_boundaries)} {len(data.draws):,} 期"
               f"（期別 {data.first_period}～{data.last_period}），資料截止 {data.last_date}。")
    corroborated_warning("本段歷史", data.corroborated_boundaries)
    if data.newer_unverified:
        st.warning("資料檔另有較新但未通過驗證的期別，未納入。")
    if data.stale:
        st.warning("資料最新一期距今超過 7 天。")
    for note in data.notes:
        st.caption(note)

    rows = records_view.records()
    mine = [r for r in rows if r["game"] == game]
    if not mine:
        st.info(f"目前沒有可對的{GAME_NAMES[game]}紀錄。請在策略選號頁「存入我的紀錄」，或在下方匯入。")
        return
    if (span := _span(game, data)) is None:
        return
    result = compare(game, mine, data.draws[span[0]:span[1]])
    others = len(rows) - len(mine)
    st.info(f"比對期別 {result.draws[0].period}～{result.draws[-1].period}，共 "
            f"{len(result.draws):,} 期、{len(mine):,} 注"
            + (f"；另有 {others:,} 筆其他彩種紀錄未比對。" if others else "。"))
    bonus_name = EXTRA_NAMES[game]
    _summary(result, bonus_name)
    _detail(result, mine, bonus_name)
    st.caption("兌獎請以發行機構公告為準。")

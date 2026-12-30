"""Bought tickets: mark them and see how they did. Kept in this session only (T-86)."""
from __future__ import annotations

from itertools import chain
from typing import Callable, Sequence

import streamlit as st

from ..domain.prizes import prize_table
from . import local_data, records_view
from .attribution import attribution_line, export_notes
from .bought import Checked, check, known_draws
from .prize import BONUS_NOTE, EXTRA_NAMES, PERIOD_FORMAT, read_period, presumed_note, rule_notes
from .records import Record, to_json
from .texts import DOWNLOAD_HINT, GAME_NAMES, LOADING_NOTICE, NO_DATA, NOT_ENABLED

_PICK = "w_bought_pick"
_MARKED = "bought_marked"  # said once, by the run after a mark


def _numbers(record: Record) -> str:
    text = " ".join(f"{x:02d}" for x in record["main"])
    return text if record["second"] is None else f"{text}｜第二區 {record['second']:02d}"


def _label(rows: list[Record], index: int) -> str:
    record = rows[index]
    mark = f"｜已購 {record['draw_period']}" if record.get("bought") else ""
    return f"第 {index + 1} 筆｜{GAME_NAMES[record['game']]}｜{_numbers(record)}{mark}"


def _marking(rows: list[Record]) -> None:
    done = st.session_state.pop(_MARKED, None)
    if done:  # emptied, so that the next period does not fall on the same tickets (T-203)
        st.session_state[_PICK] = []
    elif _PICK in st.session_state:  # records may have been cleared since the last run
        st.session_state[_PICK] = [i for i in st.session_state[_PICK] if i < len(rows)]
    picked = st.multiselect("選擇紀錄", list(range(len(rows))),
                            format_func=lambda i: _label(rows, i), key=_PICK,
                            placeholder="選要標記的紀錄")
    typed = st.text_input("購買的期別", key="w_bought_period", max_chars=20,
                          help=PERIOD_FORMAT)
    with st.container(horizontal=True):
        buy = st.button("標記為實際購買")
        undo = st.button("改回僅產生")
    if done:
        st.success(done)
    if not (buy or undo):
        return
    if not picked:
        st.error("請先選擇紀錄。")
        return
    if buy and len({rows[i]["game"] for i in picked}) > 1:
        st.error("大樂透與威力彩的期別各自編號，請分開標記；未做任何變更。")
        return
    period, problem = read_period(typed)
    if buy and period is None:
        st.error(problem or f"請填期別（{PERIOD_FORMAT}）。")
        return
    if buy and (other := sum(bool(rows[i].get("bought")) and rows[i]["draw_period"] != period
                             for i in picked)):
        st.error(f"所選紀錄中有 {other} 筆已標記為其他期別，未做任何變更。"
                 "要改期別，請先按「改回僅產生」再重新標記。")
        return
    for index in picked:
        if buy:
            rows[index].update(bought=True, draw_period=period)
        else:
            rows[index].pop("bought", None)
            rows[index].pop("draw_period", None)
    if buy:
        st.session_state[_MARKED] = f"已標記 {len(picked)} 筆（期別 {period}）。"
    st.rerun()


def _row(item: Checked, game: str) -> dict[str, object]:
    record, known = item.record, item.known
    if known is None:
        drawn, note = "", "尚無這一期的資料"
    else:
        draw = known.draw
        extra = "" if draw.extra is None else f"｜{EXTRA_NAMES[game]} {draw.extra:02d}"
        drawn = f"{draw.date}：{' '.join(f'{x:02d}' for x in draw.main)}{extra}"
        note = "每日來源，待年度檔核對" if known.pending else ""
    return {"筆": item.index, "期別": record["draw_period"], "號碼": _numbers(record),
            "開獎": drawn, "第一區命中": "" if item.hits is None else str(item.hits),
            "含特別號" if game == "L" else "第二區命中":
                "" if item.bonus is None else "是" if item.bonus else "否",
            "獎級": item.tier, "註記": note}


def _listing(game: str, rows: list[Record]) -> None:
    """What is bought, when there are no draws to set it against (T-205)."""
    st.dataframe([{"筆": index, "期別": record["draw_period"], "號碼": _numbers(record)}
                  for index, record in enumerate(rows, 1)
                  if record["game"] == game and record.get("bought")], hide_index=True)


def _game(game: str, rows: list[Record], shown: list[str]) -> None:
    """Adds the game to `shown` when draws of the data are on the page."""
    st.markdown(f"**{GAME_NAMES[game]}**")
    # a bought period may lie in an earlier verified segment (T-179)
    data = local_data.current(game, every_segment=True)
    health = local_data.current_health(game)
    if data is None or health is None:
        st.info(f"{NOT_ENABLED}（{NO_DATA}）。無法核對。")
        return
    if local_data.loading():
        st.info(LOADING_NOTICE)
        return
    for problem in dict.fromkeys(p for p in (data.problem, health.problem) if p):
        st.warning(problem)
    known = known_draws(chain(*data.earlier, data.draws), health.latest_draw,
                        health.daily_draws, health.daily_mismatch)
    if not known:
        return
    shown.append(game)
    newest = known[max(known)].draw
    state = f"資料最新期別 {newest.period}（{newest.date}）"
    if data.stale:
        state += "；**資料過期**"
    if health.overdue:
        state += f"；應到期未取得 {len(health.overdue)} 期"
    if health.daily_halted:
        state += "；每日來源已停止"
    st.caption(state + "。更新狀態詳見「資料健康」頁。")
    for note in data.notes:
        st.caption(note)
    checked = check(game, rows, known)
    waiting = sum(item.known is None for item in checked)
    st.info(f"已購 {len(checked)} 注：可核對 {len(checked) - waiting} 注，"
            f"尚無該期資料 {waiting} 注。")
    st.dataframe([_row(item, game) for item in checked], hide_index=True)
    # the tables that judged these periods; an unjudged ticket names none (SPEC 4.2)
    used = (prize_table(game, item.known.draw.period) for item in checked
            if item.bonus is not None)
    if notes := rule_notes(game, (table.first_period for table in used if table is not None)):
        st.caption(f"獎級規則表：{notes}。")
    if basis := presumed_note(game, (table.first_period for item in checked
                                     if item.bonus is not None
                                     and (table := prize_table(game, item.known.draw.period)))):
        st.caption(basis)
    if game == "L":
        st.caption(BONUS_NOTE)


def render(below: Callable[[], Sequence[str]] = tuple) -> None:
    """`below` draws what follows on the page and names the games whose draws it showed:
    the page has one folded attribution box, under all of it (SPEC 8.4, T-178, T-194)."""
    shown: list[str] = []
    _bought(shown)
    shown.extend(below())
    attribution_line(*shown)


def _bought(shown: list[str]) -> None:
    st.subheader("我的購號")
    st.caption("只記號碼、期別與是否實際購買，**不記任何金額**；上傳的檔案會送到伺服器，"
               "請勿放金額。購買標記只在 JSON 檔裡，CSV 不含。")
    st.caption("核對功能尚未以實際開獎資料驗收；兌獎以發行機構公告為準。")
    rows = records_view.records()
    if not rows:
        st.write("目前沒有紀錄。先在策略選號頁「存入我的紀錄」，或匯入紀錄檔。")
        return
    _marking(rows)
    bought = [game for game in GAME_NAMES if any(
        r.get("bought") and r["game"] == game for r in rows)]
    for game in bought:
        _game(game, rows, shown)
        if game not in shown:
            _listing(game, rows)
    st.download_button("下載 JSON（含購買標記）", to_json(rows, export_notes(rows)),
                       "lotto_records.json",
                       "application/json", on_click="ignore")
    st.caption(DOWNLOAD_HINT)

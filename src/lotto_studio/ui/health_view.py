"""Data health page (SPEC 8, T-55). Shows the report local_data hands over, nothing else."""
from __future__ import annotations

from typing import Sequence

import streamlit as st

from ..domain.games import GAMES
from . import local_data
from .attribution import (DATASET_NAME, DATASET_URL, LICENCE_NAME, LICENCE_URL, PROVIDER,
                          VERIFIED_ON)
from .main_stats_view import data_problem
from .texts import CORROBORATED, GAME_NAMES, boundary_name, segment_name
from .widgets import corroborated_warning, init

# SPEC 8 status words and what they mean here
STATUS_TEXT = {
    "OK": "目前沒有偵測到問題。",
    "STALE": "最新一期距今超過 7 天。",
    "GAP": "有缺期，逐筆列於下方。",
    "GAP_UNVERIFIED": "無法確認期間是否完整（首期之前，或跨年邊界未能依開獎日程確認）。",
    "CONFLICT": "來源不一致或日期順序異常；相關期別不納入可用集合。",
    "BLOCKED": "有期別未能通過來源與使用權利檢查。",
}

def _listing(title: str, column: str, values: Sequence[str]) -> None:
    st.markdown(f"**{title}：{len(values):,} 筆**")
    if values:
        st.table([{column: v} for v in values], hide_index=True,
                 height=360 if len(values) > 10 else "content")


def _missing_text(entry: str) -> str:
    return f"民國 {entry.split(':')[0]} 年整年" if entry.endswith(": whole year") else entry


def _summary(health: local_data.Health) -> None:
    years = health.corroborated_boundaries
    st.markdown("**狀態：" + "、".join(health.status) + "**")
    for flag in health.status:
        st.markdown(f"- {flag}：{STATUS_TEXT.get(flag, '未定義的狀態。')}")
    corroborated_warning("本資料檔的區段", years)
    span = f"{health.earliest}～{health.latest}" if health.latest else "無可用期別"
    st.table([{"項目": name, "值": value} for name, value in (
        ("未隔離期別數", f"{health.rows:,}"),
        (f"{segment_name(years)}內期別數", f"{health.verified_rows:,}"),
        ("開獎日期範圍", span),
        ("單一來源期別數（single_source）", f"{health.single_source_rows:,}"),
        ("使用者手動提供之期別數（owner_supplied）", f"{health.owner_supplied_rows:,}"),
        ("缺特別號／第二區的期別數", f"{health.missing_extra:,}"),
        ("開獎日程版本", health.calendar_version),
    )], hide_index=True)


def _gaps(health: local_data.Health) -> None:
    if health.missing is None:
        st.markdown("**缺期：期別格式不符，無法依序號判定**")
    else:
        _listing("缺期", "缺少的期別", [_missing_text(x) for x in health.missing])
    st.caption("依年內序號判定；某年最後一筆之後缺的期別無法由序號看出，"
               "也看不出最早一期之前缺了什麼。")
    if health.unverified_boundaries is None:
        st.markdown("**跨年邊界：無法判定**")
    else:
        joined = health.corroborated_boundaries
        _listing("未確認且未接合的跨年邊界" if joined else "未確認的跨年邊界", "年度",
                 [boundary_name(y) for y in health.unverified_boundaries if y not in joined])
        if joined:
            _listing(f"已接合的跨年邊界，{CORROBORATED}", "年度",
                     [boundary_name(y) for y in joined])
    _listing("隔離的衝突期別（不納入可用集合）", "期別", health.quarantined_periods)
    _listing("日期順序異常的期別", "期別", health.integrity_errors)


def _segments(health: local_data.Health) -> None:
    st.markdown(f"**{segment_name(health.corroborated_boundaries)}："
                f"{len(health.segments):,} 段**")
    if health.segments:
        st.table([{"起始期別": s["first_period"], "結束期別": s["last_period"],
                   "起始日期": s["first_date"], "結束日期": s["last_date"],
                   "期數": s["rows"]} for s in health.segments], hide_index=True)
    st.caption("選號與統計頁只使用最後一段；不同區段不合併。")


def _attribution(health: local_data.Health) -> None:
    st.markdown("**資料來源顯名**")
    st.table([{"來源代號": name, "觀測列數": rows} for name, rows in health.sources],
             hide_index=True)
    if health.dataset_72921:
        years = "、".join(str(y) for y in health.years) or "期別格式不符，無法判定"
        st.markdown(
            f"- 提供機關：{PROVIDER}\n"
            f"- 年份（民國）：{years}\n"
            f"- 資料集名稱：[{DATASET_NAME}]({DATASET_URL})（政府資料開放平臺資料集 72921）\n"
            f"- 授權名稱與網址：[{LICENCE_NAME}]({LICENCE_URL})")
        st.caption(f"資料集名稱與授權核實日 {VERIFIED_ON}。上述授權指資料集本身；"
                   "資料集連結的年度開獎檔授權另行認定。")
    else:
        st.caption("本檔沒有已登錄於資料集 72921 的來源，不套用該資料集的顯名與授權。")
    for note in health.notes:
        st.caption(note)


def render() -> None:
    """Call only when a data directory is configured."""
    st.caption("只讀取本機私人資料檔並即時檢查，不寫入、不下載、不上傳。")
    game = st.radio("彩種", list(GAMES), format_func=GAME_NAMES.__getitem__,
                    horizontal=True, key=init("w_health_game", "L"))
    health = local_data.current_health(game)
    if health is None:
        return
    if health.problem:
        data_problem(health)
        return
    _summary(health)
    _segments(health)
    _gaps(health)
    _attribution(health)

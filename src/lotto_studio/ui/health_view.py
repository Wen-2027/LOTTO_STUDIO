"""Data health page (SPEC 8, T-55). Shows the report local_data hands over, nothing else."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Mapping, Sequence

import streamlit as st

from ..domain.games import GAMES
from . import copy_button, deploy_data, local_data
from .attribution import (DATASET_NAME, LICENCE_URL, PROVIDER,  # noqa: F401 (re-exported)
                          VERIFIED_ON, attribution_lines, attribution_title)
from .main_stats_view import data_problem
from .texts import CORROBORATED, GAME_NAMES, boundary_name, segment_name
from .widgets import corroborated_warning, init

# SPEC 8 status words as shown; SPEC 8.2 keeps the GAP_UNVERIFIED mark itself on screen
STATUS_LABEL = {
    "OK": "正常",
    "STALE": "資料過期",
    "GAP": "缺期",
    "GAP_UNVERIFIED": "期間未確認（GAP_UNVERIFIED）",
    "CONFLICT": "來源衝突",
    "BLOCKED": "權利未確認",
}
# what they mean here
STATUS_TEXT = {
    "OK": "目前沒有偵測到問題。",
    "STALE": "最新一期距今超過 7 天。",
    "GAP": "有缺期，逐筆列於下方。",
    "GAP_UNVERIFIED": "無法確認期間是否完整（首期之前，或跨年邊界未能依開獎日程確認）。",
    "CONFLICT": "來源不一致或日期順序異常；相關期別不納入可用集合。",
    "BLOCKED": "有期別未能通過來源與使用權利檢查。",
}


# data.runs.WORDS: how the last automatic update ended
ATTEMPT_TEXT = {
    "ok": "成功",
    "partial": "驗證失敗：檔案已下載，部分內容未通過檢查，沒有入庫",
    "denied": "下載失敗：來源拒絕，或仍在等待期內",
    "rate_limited": "下載失敗：來源要求暫緩",
    "wait_requested": "下載失敗：來源要求暫緩",
    "failed": "下載失敗：下載或讀取來源檔未完成",
    "unreadable": "更新紀錄無法讀取",
}


# data.runs.PROBLEMS: the update went on, but not everything was looked up (T-216, T-219)
RUN_PROBLEM_TEXT = {
    "index_failed": ("下載連結清單取得失敗", "本次改用先前成功取得並存下的清單，"
                     "之後新增或變更的連結不會在其中。"),
    "new_year_failed": ("新年度下載連結查詢失敗", "平台清單尚未列出新年度，向國庫署查詢未完成；"
                        "沒有已知連結時，新年度的年度檔本次未取得。"),
    "new_year_unlisted": ("新年度下載連結仍查不到", "元旦已過 31 天，平台清單與向國庫署的查詢"
                          "仍沒有新年度。"),
}


def _attempt_result(health: local_data.Health) -> str:
    """The attempt in words; never plain success while something could not be looked up."""
    text = ATTEMPT_TEXT.get(health.attempt, "尚無自動更新紀錄")
    if not health.run_problems:
        return text
    named = "、".join(RUN_PROBLEM_TEXT[code][0] for code in health.run_problems)
    return f"{'未完全成功' if health.attempt == 'ok' else text}：{named}"


DAILY_HALTED_TEXT = {  # data.daily.halted
    "stopped": "每日來源已停止讀取，直到人工確認後解除：來源拒絕或限流，或頁面出現權利字樣、"
               "內容不符。原因見 NAS 的 status。",
    "unreadable": "每日來源的紀錄無法讀取，因此不再讀取每日結果頁，請檢查資料目錄。",
}
DAILY_SKIPPED_TEXT = {  # data.daily.check_rows
    "source": "含有其他來源的列",
    "unreadable": "損壞或內容不符格式",
    "size": "超過大小上限",
}


def _plain(value: object) -> str:
    """A value read from an imported file, made inert for Markdown."""
    return re.sub(r"([\\`*_\[\]<>|~$:])", r"\\\1", " ".join(str(value).split()))


def _listing(title: str, column: str, values: Sequence[str]) -> None:
    st.markdown(f"**{title}：{len(values):,} 筆**")
    if values:
        st.table([{column: _plain(v)} for v in values], hide_index=True,
                 height=360 if len(values) > 10 else "content")


def _whole(title: str, value: str) -> None:
    """A long value without spaces: a table cell would cut it off without a sign."""
    st.markdown(f"**{title}**")
    st.code(value, language=None, wrap_lines=True)


def _missing_text(entry: str) -> str:
    return f"民國 {entry.split(':')[0]} 年整年" if entry.endswith(": whole year") else entry


def _taipei(utc: str) -> str:
    """Taiwan time of a UTC stamp; it has no daylight saving time."""
    if not utc:
        return "無紀錄"
    moment = datetime.strptime(utc, "%Y-%m-%dT%H:%M:%SZ") + timedelta(hours=8)
    return f"{moment:%Y-%m-%d %H:%M}"


def _nas_verdicts(any_one: local_data.Health,
                  good: Mapping[str, local_data.Health]) -> list[tuple[str, str]]:
    """The NAS update that should have arrived, and how its last attempt ended."""
    out = []
    if any(h.run_missing for h in good.values()):
        out.append(("error", (
            "同步過期：未收到 NAS 應有的更新結果。NAS 沒有執行更新，或加密資料包沒有同步成功。"
            "雲端無法分辨是哪一種，請在 NAS 執行監看指令確認。") if local_data.remote()
            else "未執行更新：這份資料目錄沒有應有的每日更新紀錄。"))
    if any_one.attempt not in ("", "ok"):
        # the recorded attempt is that of the yearly files; the daily page has its own log
        daily = ("每日來源另行讀取，已取得的最新期別見下方。"
                 if any(h.daily_draw for h in good.values()) else "")
        out.append(("error", f"年度檔{ATTEMPT_TEXT[any_one.attempt]}"
                             f"（{_taipei(any_one.attempt_at)}）。{daily}"))
    return out


def _file_verdicts(game: str, h: local_data.Health) -> list[tuple[str, str]]:
    """Trouble with what one game holds: refused or differing rows, missing periods."""
    out = []
    if h.quarantined_periods or h.integrity_errors or "BLOCKED" in h.status:
        out.append(("error", f"驗證失敗：{GAME_NAMES[game]}有期別被隔離或未通過檢查，"
                             "列於下方明細。"))
    if h.daily_skipped:
        out.append(("error", f"每日來源未採用：{GAME_NAMES[game]}的每日資料檔"
                             f"{DAILY_SKIPPED_TEXT[h.daily_skipped]}，已略過；"
                             "年度檔資料照常使用。"))
    if h.daily_mismatch:
        out.append(("error", f"來源不符：{GAME_NAMES[game]}的每日來源與年度檔有 "
                             f"{len(h.daily_mismatch):,} 期不同"
                             f"（{'、'.join(map(_plain, h.daily_mismatch[-3:]))}）。"
                             "每日來源的那幾列已隔離、不進統計與回測；年度檔資料照常使用。"))
    if h.missing is None or h.missing:
        out.append(("error", f"驗證失敗：{GAME_NAMES[game]}有缺期，或無法判定有無缺期，"
                             "列於下方明細。"))
    return out


def _normal_text(any_one: local_data.Health, good: Mapping[str, local_data.Health]) -> str:
    have = ("應取得的期別都已取得（部分是每日待核，年度檔未核對），"
            if any(h.daily_included for h in good.values()) else "應入庫的期別都已入庫，")
    text = "資料正常：" + have + (
        "最近一次更新沒有錯誤。" if any_one.attempt else "尚無自動更新紀錄。")
    if any("GAP_UNVERIFIED" in h.status for h in good.values()):
        text += "部分期間是否完整未經官方核實，見下方明細。"
    return text


def _verdicts(reports: Mapping[str, local_data.Health]) -> list[tuple[str, str]]:
    """(st function, text), the most basic trouble first; "normal" only if there is none."""
    good = {game: h for game, h in reports.items() if not h.problem}
    any_one, out = next(iter(good.values())), []
    out += [("error", f"{GAME_NAMES[game]}未載入：{h.problem}")
            for game, h in reports.items() if h.problem]
    if any_one.unconfirmed:
        out.append(("error", local_data.unconfirmed_text(any_one.unconfirmed)))
    out += _nas_verdicts(any_one, good)
    for code in any_one.run_problems:
        name, meaning = RUN_PROBLEM_TEXT[code]
        out.append(("error", f"{name}（{_taipei(any_one.attempt_at)}）：{meaning}"))
    if any_one.daily_halted:
        out.append(("error", DAILY_HALTED_TEXT[any_one.daily_halted]))
    for game, h in good.items():
        out += _file_verdicts(game, h)
        if h.overdue:
            days = "、".join(h.overdue[-3:]) + ("等" if len(h.overdue) > 3 else "")
            why = ("最近一次下載成功，但其中沒有這些期別。"
                   if h.attempt == "ok" and not (h.run_missing or h.run_problems) else "")
            out.append(("error" if h.late else "warning",
                        f"資料過期：{GAME_NAMES[game]}有 {len(h.overdue):,} 期應入庫而未入庫"
                        f"（開獎日 {days}）。{why}"))
    if out:
        return out
    return [("success", _normal_text(any_one, good))]


def _number(value: int | None) -> str:
    return "缺" if value is None else f"{value:02d}"


# The one meaning of these on the whole page (T-31): the overview, the detail and the summary.
# "Yearly" is what the yearly files hold; "usable" adds the daily draws that directly continue
# it and are calculated with, which no yearly file has confirmed (SPEC 8.5).
YEARLY_LATEST = "年度檔最新期別"
YEARLY_ROWS = "年度檔正式期數"
USABLE_LATEST = "最新可計算期別"


def _yearly_rows(health: local_data.Health) -> str:
    return f"{health.rows - health.daily_included:,}"


def _usable_rows(health: local_data.Health) -> str:
    """The total as before, saying how many of it no yearly file has confirmed."""
    included = health.daily_included
    return f"{health.rows:,}" + (f"（含每日待核 {included:,} 筆）" if included else "")


def _draw_rows(good: Mapping[str, local_data.Health]) -> dict:
    """The rows of the latest draws: name -> what it says for a game's report."""
    rows = {
        USABLE_LATEST: lambda h: _plain(h.latest_draw.get("period", "無")),
        "開獎日期": lambda h: _plain(h.latest_draw.get("date", "無")),
        "開獎號碼": lambda h: " ".join(map(_number, h.latest_draw.get("main", ()))) or "無",
        "特別號／第二區": lambda h: _number(h.latest_draw.get("extra")),
        "資料是否過期": lambda h: f"過期 {len(h.overdue):,} 期" if h.overdue else "未過期",
        YEARLY_LATEST: lambda h: _plain(h.yearly_draw.get("period", "無")),
        "年度檔最新開獎日期": lambda h: _plain(h.yearly_draw.get("date", "無")),
        YEARLY_ROWS: _yearly_rows,
        "可計算期數": _usable_rows,
        "成功入庫時間（以來源檔取得時間計）": lambda h: _taipei(h.stored_at)
        + ("（最新可計算期，屬每日待核）" if h.daily_included else ""),
        "下次預定更新": lambda h: _taipei(h.next_update),
    }
    if any(h.daily_draw for h in good.values()):
        rows |= {
            "每日來源最新期別（待年度檔核對）": lambda h: _plain(h.daily_draw.get("period", "無")),
            "每日來源開獎日期": lambda h: _plain(h.daily_draw.get("date", "無")),
            "每日來源號碼": lambda h: " ".join(map(_number, h.daily_draw.get("main", ()))) or "無",
            "每日來源特別號／第二區": lambda h: (
                _number(h.daily_draw["extra"]) if h.daily_draw else "無"),
            "每日來源是否納入統計與回測": lambda h: "無" if not h.daily_draw else (
                "已納入：與年度檔資料連續" if h.daily_used else "未納入：與年度檔資料不連續"),
            "每日來源待核對累計期數（逐期見明細）": lambda h: f"{len(h.daily_draws):,}",
        }
    return rows


def _cloud_facts(one: local_data.Health, missing: bool) -> list[tuple[str, str]]:
    """What only the cloud copy knows about its sync."""
    if not local_data.remote():
        return []
    return [("雲端：最近同步時間（資料包建立）", _taipei(one.packed_at)),
            ("雲端：同步是否過期", "過期" if missing else "未過期"),
            ("雲端：讀取狀態" + ("" if deploy_data.configured() else "（瀏覽器回報）"), "失敗，沿用最後有效資料" if one.unconfirmed else "成功")]


def _overview(reports: Mapping[str, local_data.Health]) -> None:
    """Whether the latest draws arrived, for both games at once."""
    good = {game: h for game, h in reports.items() if not h.problem}
    if not good:
        return
    st.subheader("更新結果")
    verdicts = _verdicts(reports)
    for level, text in verdicts:
        getattr(st, level)(text)
    if verdicts[0][0] != "success":
        st.caption("下列為最後有效資料；沒有取得的期別不補、不推測。")

    rows = _draw_rows(good)
    left, right = st.columns(2, gap="medium")
    left.table([{"項目": name} | {GAME_NAMES[game]: value(h) for game, h in good.items()}
                for name, value in rows.items()], hide_index=True)
    one = next(iter(good.values()))
    missing = any(h.run_missing for h in good.values())
    facts = [("NAS：年度檔最近下載嘗試", _taipei(one.attempt_at)),
             ("NAS：年度檔嘗試結果", _attempt_result(one)),
             ("NAS：年度檔最近成功下載", _taipei(one.download_at)),
             ("NAS：年度檔最近全部通過驗證", _taipei(one.success_at))]
    facts += _cloud_facts(one, missing)
    right.table([{"更新狀態": name, "內容": value} for name, value in facts], hide_index=True)
    st.caption("時間為台灣時間。號碼取自未隔離的最新一期；缺期與來源標示見下方明細。"
               f"下載成功不代表有新期別：是否正式入庫以「{YEARLY_LATEST}」為準；"
               f"「{USABLE_LATEST}」與其號碼可能含年度檔未核對的每日待核期。"
               "下次更新依固定開獎日程推算，是最早嘗試時間，不保證當時已有新資料。"
               + ("每日來源為發行機構中國信託商業銀行的開獎結果頁（lotto.ctbcbank.com）。"
                  if any(h.daily_draw for h in good.values()) else ""))


# The copyable summary (L-A00 8303189461): made from the two reports the page already holds.
# Only the fields named here go in, each in a fixed format or NV; no drawn numbers, tables,
# error texts, data hashes, addresses or paths.
NV = "NV"
PERIOD = re.compile(r"[0-9]{9}")
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
GAP = re.compile(r"[0-9]{9}|[0-9]{1,3}: whole year")
LISTED = 10  # the latest entries of a list that are written out
HALTED_WORDS = {"stopped": "已停止讀取，需人工確認後解除", "unreadable": "紀錄無法讀取，已停止讀取"}


def _only(pattern: re.Pattern[str], value: object) -> str:
    text = str(value)
    return text if pattern.fullmatch(text) else NV


def _when(utc: str) -> str:
    """A recorded UTC stamp in Taiwan time; NV if there is none or it is not one."""
    try:
        return _taipei(utc) if utc else NV
    except ValueError:
        return NV


def _some(values: Sequence[str]) -> str:
    """The latest LISTED of ``values`` in brackets; nothing for none."""
    if not values:
        return ""
    cut = f"；只列最後 {LISTED} 筆" if len(values) > LISTED else ""
    return f"（{'、'.join(values[-LISTED:])}{cut}）"


def _period_day(draw: Mapping[str, object]) -> str:
    return f"{_only(PERIOD, draw.get('period', ''))}（{_only(DAY, draw.get('date', ''))}）"


def _game_summary(health: local_data.Health) -> list[str]:
    if health.problem:  # the reason is not copied
        return [f"未載入（{NV}）"]
    waiting = [_only(DAY, draw.get("date", "")) for draw in health.daily_draws]
    used = f"｜其中併入計算 {health.daily_included:,} 筆" if waiting else ""
    gaps = (f"{NV}（期別格式無法判定）" if health.missing is None else
            f"{len(health.missing):,} 筆" + _some(
                [_missing_text(entry) if GAP.fullmatch(entry) else NV for entry in health.missing]))
    lines = [  # the yearly file and the daily page are told apart (SPEC 8.5)
        f"{YEARLY_LATEST}：{_period_day(health.yearly_draw)}",
        f"{YEARLY_ROWS}：{_yearly_rows(health)}",
        f"每日待核：{len(waiting):,} 筆{_some(waiting)}{used}",
        f"逾期（兩種來源都沒有）：{len(health.overdue):,} 期"
        + _some([_only(DAY, day) for day in health.overdue]),
        f"缺期：{gaps}",
        "狀態：" + ("、".join(STATUS_LABEL.get(flag, NV) for flag in health.status) or NV),
    ]
    if health.daily_included:
        lines.insert(2, f"{USABLE_LATEST}：{_period_day(health.latest_draw)}（年度檔未核對）｜"
                        f"可計算期數：{_usable_rows(health)}")
    if health.daily_mismatch:
        lines.append(f"每日來源與年度檔不符：{len(health.daily_mismatch):,} 期（已隔離）")
    if health.daily_skipped:
        lines.append(f"每日資料檔略過：{DAILY_SKIPPED_TEXT.get(health.daily_skipped, NV)}")
    if health.quarantined_periods or health.integrity_errors:
        lines.append(f"隔離衝突：{len(health.quarantined_periods):,} 期｜"
                     f"日期順序異常：{len(health.integrity_errors):,} 期")
    return lines


def update_summary(reports: Mapping[str, local_data.Health], app_version: str) -> str:
    """Plain lines about both games' update state, for the owner to copy.

    "No overdue sync" is not evidence that the schedule ran: run_missing is False whenever
    nothing is overdue, and the update log does not tell a scheduled run from a manual one."""
    lines = [f"LOTTO_STUDIO 更新摘要（台灣時間；缺值或無法判定標 {NV}）",
             app_version or f"程式版本：{NV}"]
    good = [h for h in reports.values() if not h.problem]
    if not good:
        lines.append(f"兩彩種都未載入：更新與同步狀態 {NV}")
    else:
        one = good[0]  # what follows is the same in every report
        if local_data.remote():
            packed_by = one.packed_by[:12] if COMMIT.fullmatch(one.packed_by) else NV
            lines.append(f"資料包建立：{_when(one.packed_at)}｜打包版本：{packed_by}")
            lines.append("雲端讀取：" + ("失敗，沿用最後有效資料" if one.unconfirmed else "成功")
                         + ("" if deploy_data.configured() else "（瀏覽器回報）"))
        else:
            lines.append("資料來源：本機資料目錄（無資料包）")
        partial = "" if len(good) == len(reports) else "；只看已載入彩種"
        lines.append("同步逾期：" + (
            "有應入庫期別沒有對應的更新紀錄（未執行或未同步，本頁分不出）"
            if any(h.run_missing for h in good)
            else f"未發現{partial}（不代表排程已執行，也不代表已取得新期）"))
        lines.append(f"排程實際執行證據：{NV}（更新紀錄分不出排程或手動）")
        lines.append(f"年度檔最近嘗試：{_when(one.attempt_at)}｜"
                     + (_attempt_result(one) if one.attempt else f"{NV}（尚無紀錄）"))
        if one.daily_halted:
            lines.append(f"每日來源：{HALTED_WORDS.get(one.daily_halted, NV)}")
        elif local_data.remote():
            lines.append("每日來源停止：未回報（舊版 NAS 的資料包看不到）")
    for game, health in reports.items():
        lines += [f"[{GAME_NAMES[game]}]", *_game_summary(health)]
    if any(h.dataset_72921 for h in good):  # SPEC 8.4, without the addresses
        lines.append(attribution_title())
    return "\n".join(lines)


def _summary(health: local_data.Health) -> None:
    years = health.corroborated_boundaries
    st.markdown("**狀態：" + "、".join(STATUS_LABEL.get(f, f) for f in health.status) + "**")
    for flag in health.status:
        st.markdown(f"- {STATUS_LABEL.get(flag, flag)}：{STATUS_TEXT.get(flag, '未定義的狀態。')}")
    corroborated_warning("本資料檔的區段", years)
    span = (f"{_plain(health.earliest)}～{_plain(health.latest)}" if health.latest
            else "無可用期別")
    st.table([{"項目": name, "值": value} for name, value in (
        ("未隔離期別數", _usable_rows(health)),
        (YEARLY_ROWS, _yearly_rows(health)),
        (f"{segment_name(years)}內期別數", f"{health.verified_rows:,}"),
        ("開獎日期範圍", span),
        ("單一來源期別數（single_source）", f"{health.single_source_rows:,}"),
        ("使用者手動提供之期別數（owner_supplied）", f"{health.owner_supplied_rows:,}"),
        ("缺特別號／第二區的期別數", f"{health.missing_extra:,}"),
        ("開獎日程版本", health.calendar_version),
    )], hide_index=True)
    _whole("資料檔 SHA-256（與 NAS 監看輸出核對）", health.digest)


def _bundle(health: local_data.Health) -> None:
    """Remote data only: which bundle this is, and what a restart forgets."""
    floor = local_data.minimum_time()
    if not floor:
        return
    st.markdown("**遠端資料包**")
    st.table([{"項目": name, "值": _plain(value)} for name, value in (
        ("建立時間（UTC）", health.packed_at),
        ("固定最低時間（UTC）", floor),
        ("資料截止日期", health.latest or "無可用期別"),
    )], hide_index=True)
    _whole("打包程式版本", health.packed_by)
    st.markdown("防回放限制：APP 重新啟動後（閒置休眠也算），伺服器只剩固定最低時間擋下舊資料包；此裝置另記得"
                "自己接受過的最新版本，清除裝置後即失效。兩者都不在時，能寫入資料庫的人可以放回在最低時間之後"
                "建立的較舊資料包。請核對建立時間與資料截止日期。")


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
        st.table([{"期別": f"{_plain(s['first_period'])}～{_plain(s['last_period'])}",
                   "開獎日期": f"{_plain(s['first_date'])}～{_plain(s['last_date'])}",
                   "期數": s["rows"]} for s in health.segments], hide_index=True)
    st.caption("策略選號與歷史統計頁只使用最後一段；不同區段不合併。")


def _waiting(health: local_data.Health) -> None:
    """Every stored draw of the daily page that no yearly file has, not only the newest."""
    if not health.daily_draws:
        return

    def used(period: str) -> str:  # those calculated with lie inside a verified segment
        return "是" if any(s["first_period"] <= period <= s["last_period"]
                          for s in health.segments) else "否"

    st.markdown(f"**每日來源已保存、待年度檔核對：{len(health.daily_draws):,} 期**")
    st.table([{"期別（開獎日期）": f"{_plain(d['period'])}（{_plain(d['date'])}）",
               "號碼｜特別號／第二區": " ".join(map(_number, d["main"])) + "｜" + _number(d["extra"]),
               "納入統計與回測": used(d["period"])} for d in health.daily_draws],
             hide_index=True)


def _source_files(health: local_data.Health) -> None:
    st.markdown("**來源檔與完整性雜湊**")
    st.caption("取自資料目錄 manifest.jsonl 的紀錄值，本頁未重新核對原始檔；兩彩種共用，不逐期對應。")
    if not health.files:
        st.caption(f"{local_data.label()}未記錄年度來源檔，無法列出來源檔網址與 SHA-256。")
    records = [("下載連結清單", health.index_file)] if health.index_file else []
    records += [("年度開獎檔", f) for f in health.files]
    if records:  # st.code: shown literally, never as Markdown
        st.code("\n\n".join(
            f"{kind}\n"
            + (f"網址（宣稱值，手動提供）：{f.url}\n匯入時間（UTC）：{f.time}"
               if f.owner_supplied else f"網址：{f.url}\n取得時間（UTC）：{f.time}")
            + f"\nSHA-256：{f.sha256}" for kind, f in records),
            language=None, wrap_lines=True)


def _attribution(health: local_data.Health) -> None:
    """Attribution and the source files, folded in one box (T-123). Problems and the source
    notes (SPEC 8.2) stay outside it."""
    title = (attribution_title() + "；來源檔網址與 SHA-256" if health.dataset_72921
             else "資料來源代號（不套用資料集 72921 的顯名）")
    with st.expander(title, key="source_box"):
        st.table([{"來源代號": _plain(name), "觀測列數": rows} for name, rows in health.sources],
                 hide_index=True)
        if health.dataset_72921:
            st.markdown("\n".join(f"- {line}" for line in attribution_lines(health)))
            st.caption(f"資料集名稱與授權核實日 {VERIFIED_ON}。")
            _source_files(health)
        else:
            st.caption("本檔沒有已登錄於資料集 72921 的來源，不套用該資料集的顯名與授權。")
    if health.manifest_skipped:
        st.caption("manifest.jsonl 有內容無法讀取或格式不符，未列出。")
    for note in health.notes:
        st.caption(note)


def render(app_version: str = "") -> None:
    """Call only when local_data.configured(). app_version: the line the page already shows."""
    st.caption("資料只取自部署設定的私人來源，讀到後由伺服器驗證簽章與內容；APP 不持有資料包金鑰。" if deploy_data.configured()
               else "瀏覽器讀取並解密資料包，伺服器驗證簽章與內容；解密內容只留在本次連線的記憶體，不落地。" if local_data.remote()
               else "只讀取本機私人資料檔並即時檢查，不寫入、不下載、不上傳。")
    if local_data.remote():
        st.info("NAS 版本較舊時，雲端版看不到「每日來源已停止」；資料是否更新請看下方開獎日期（年度檔與每日待核分列）。")
    reports = {game: local_data.current_health(game) for game in GAMES}
    if any(h is None for h in reports.values()):
        return
    st.subheader("更新摘要")
    summary = update_summary(reports, app_version)
    copy_button.render(summary, key="copy_update_summary")
    st.code(summary, language=None, wrap_lines=True, height=240)
    st.caption("只有版本、狀態、日期、期別與筆數；不含開獎號碼、路徑、網址或金鑰。")
    _overview(reports)
    st.subheader("明細")
    game = st.radio("彩種", list(GAMES), format_func=GAME_NAMES.__getitem__,
                    horizontal=True, key=init("w_health_game", "L"))
    health = reports[game]
    if health.problem:
        data_problem(health)
        return
    left, right = st.columns(2, gap="medium")
    with left:
        _summary(health)
        _bundle(health)
    with right:
        _segments(health)
        _gaps(health)
    _waiting(health)
    _attribution(health)

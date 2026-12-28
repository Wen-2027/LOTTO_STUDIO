"""SPEC 8.4 attribution: under every page that shows figures from the data file, and in
exported record files that were made with it."""
from __future__ import annotations

import re
from typing import Sequence

import streamlit as st

from . import local_data
from .records import Record, from_history, official_use
from .texts import GAME_NAMES

# SPEC 8.4 attribution; title and licence read from the data.gov.tw metadata of dataset 72921
PROVIDER = "財政部國庫署"
DATASET_NAME = "公益彩券開獎號碼及各獎項彩金相關資料"
DATASET_URL = "https://data.gov.tw/dataset/72921"
LICENCE_NAME = "政府資料開放授權條款第1版"
LICENCE_URL = "https://data.gov.tw/license"
VERIFIED_ON = "2026-12-24"
# publishedDate and modifiedDate of the dataset 72921 metadata
PUBLISHED, MODIFIED, LISTING_CHECKED = "2017-12-21", "2025-06-13", "2026-12-25"
# fixed sentences of the licence attachment; the licence is void without them
STATEMENT = ("此開放資料依政府資料開放授權條款 (Open Government Data License) 進行公眾釋出，"
             "使用者於遵守本條款各項規定之前提下，得利用之。")
LICENCE_LINE = f"政府資料開放授權條款：{LICENCE_URL}"
ISSUER = "中國信託商業銀行"  # issuer column of the dataset's link list
PROCESSED = "本工具已解析、整理並計算衍生統計。"
NOT_AFFILIATED = ("本工具與財政部國庫署、中國信託商業銀行及台灣彩券無隸屬關係，"
                  "未獲其推薦、認可或背書。")
SCOPE = "下列授權聲明僅指政府資料開放平臺資料集 72921："
COVERAGE = ("年度開獎檔由該資料集連結、發行機構提供，"
            "是否適用上述授權條款尚未完全核實。")


DAILY_PAGE = "https://lotto.ctbcbank.com/result_all.htm"  # data.fetch.DAILY_URL
_LINK = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")


def _span(times: Sequence[str]) -> str:
    return "未記錄" if not times else "～".join(dict.fromkeys((min(times), max(times))))


def attribution_lines(health: local_data.Health, kept: Sequence[int] = ()) -> list[str]:
    """Markdown lines; call only when health.dataset_72921, or with an empty Health() when
    nothing is loaded. `kept`: years that records hold. File values are pre-validated."""
    years = "、".join(str(y) for y in sorted({*health.years, *kept})) or (
        "期別格式不符，無法判定" if health.rows else "未載入資料，無法列出")
    version = f"資料集版本號：平臺未提供；詮釋資料上架 {PUBLISHED}、更新 {MODIFIED}（{LISTING_CHECKED} 查核）"
    if health.index_file is not None:
        version += f"；下載連結清單取得時間（UTC）{health.index_file.time}"
    times = f"匯入時間（寫入本機資料檔，UTC）：{_span(health.imported)}"
    if health.downloaded:
        direct = [f.time for f in health.files if not f.owner_supplied]
        times = f"年度檔取得時間（UTC）：{_span(direct)}；{times}"
    lines = [
        f"提供機關：{PROVIDER}；資料年份（民國）：{years}",
        f"資料集名稱：[{DATASET_NAME}]({DATASET_URL})（政府資料開放平臺資料集 72921）",
        SCOPE,
        STATEMENT,
        LICENCE_LINE,
        COVERAGE,
        f"授權名稱與網址：[{LICENCE_NAME}]({LICENCE_URL})",
        f"年度開獎檔來源（資料集清單所載發行機構）：{ISSUER}",
        version,
        times,
        PROCESSED + NOT_AFFILIATED,
    ]
    if health.other_rows:
        lines.append(f"資料檔另有 {health.other_rows:,} 列觀測來自其他來源，不適用上述顯名與授權。")
    return lines


def export_notes(records: Sequence[Record]) -> list[str]:
    """Plain-text attribution of an exported record file; empty when no record used data
    from a source. The yearly files and the daily result page are named apart."""
    history, daily = official_use(records)
    out: list[str] = []
    for game in history:
        health = local_data.current_health(game)
        loaded = health is not None and not health.problem and health.dataset_72921
        held = [r.get("data_years", ()) for r in records
                if r["game"] == game and from_history(r)]
        kept = sorted({year for years in held for year in years})
        if loaded:
            said = ("以下時間依匯出當下載入的資料；年份併列該資料與紀錄產生時記下的年份。" if kept
                    else "以下年份與時間依匯出當下載入的資料。")
        else:
            said = ("匯出當下沒有可列出年份與取得時間的資料；以下年份是紀錄產生時記下的資料年份。"
                    if kept else "匯出當下沒有可列出年份與取得時間的資料。")
        out.append(f"【{GAME_NAMES[game]}：年度開獎檔】部分紀錄產生時載入了開獎歷史資料。" + said)
        out += attribution_lines(health if loaded else local_data.Health(), kept)
        if kept and not loaded and not all(held):
            out.append("另有紀錄沒有記下產生時的資料年份（舊版紀錄或 CSV 匯入），其資料年份無法列出。")
        if loaded and health.daily_used:
            out.append("匯出當下載入的歷史另含取自發行機構每日開獎結果頁、待年度檔核對的期別；"
                       "該部分不適用上述授權。")
    if daily:
        names = "、".join(GAME_NAMES[g] for g in daily)
        out.append(f"【{names}：每日來源】部分紀錄以發行機構（{ISSUER}）每日開獎結果頁的號碼"
                   f"作為上期號碼，待年度檔核對：{DAILY_PAGE}")
        out.append("每日開獎結果頁不是年度開獎檔，不適用政府資料開放平臺資料集 72921 的授權聲明。"
                   + PROCESSED + NOT_AFFILIATED)
    return [_LINK.sub(r"\1 \2", line) for line in out]


def attribution_title(subject: str = "") -> str:
    """The header of the folded attribution: provider, licence and its open question."""
    return f"資料來源顯名{subject}：{PROVIDER}資料集 72921，{LICENCE_NAME}（年度檔適用性未完全核實）"


def attribution_line(*games: str) -> None:
    """SPEC 8.4 attribution under other pages that show figures from the same file: one
    folded box per page (T-123), for the games whose figures are on it."""
    shown = {}
    for game in dict.fromkeys(games):
        health = local_data.current_health(game)
        if health is not None and not health.problem and health.dataset_72921:
            shown[game] = health
    if not shown:
        return
    with st.expander(attribution_title(f"（{'、'.join(GAME_NAMES[g] for g in shown)}）")):
        for game, health in shown.items():
            st.caption("  \n".join([f"**資料來源顯名（{GAME_NAMES[game]}）**",
                                   *attribution_lines(health)]))
        st.caption("來源檔網址與 SHA-256 見「資料健康」頁。")

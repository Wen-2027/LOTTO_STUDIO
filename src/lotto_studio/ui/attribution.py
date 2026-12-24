"""SPEC 8.4 attribution, shown by every page that shows figures from the data file."""
from __future__ import annotations

import streamlit as st

from . import local_data

# SPEC 8.4 attribution; title and licence read from the data.gov.tw metadata of dataset 72921
PROVIDER = "財政部國庫署"
DATASET_NAME = "公益彩券開獎號碼及各獎項彩金相關資料"
DATASET_URL = "https://data.gov.tw/dataset/72921"
LICENCE_NAME = "政府資料開放授權條款第1版"
LICENCE_URL = "https://data.gov.tw/license"
VERIFIED_ON = "2026-12-24"


def attribution_line(game: str) -> None:
    """SPEC 8.4 attribution under other pages that show figures from the same file."""
    health = local_data.current_health(game)
    if health is None or health.problem or not health.dataset_72921:
        return
    years = "、".join(str(y) for y in health.years) or "期別格式不符，無法判定"
    st.caption(f"資料來源：{PROVIDER}；年份（民國）{years}；[{DATASET_NAME}]({DATASET_URL})；"
               f"[{LICENCE_NAME}]({LICENCE_URL})。授權指資料集本身，年度開獎檔授權另行認定。")

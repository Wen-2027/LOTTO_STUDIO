"""Records section. The server keeps the data in st.session_state only (no cache, no files);
an opt-in copy in the visitor's browser is device_store's."""
from __future__ import annotations

import streamlit as st

from .records import MAX_ROWS, Record, parse_upload, to_csv, to_json
from .texts import DOWNLOAD_HINT, GAME_NAMES, USER_INPUT

SHOWN_ERRORS = 100


def records() -> list[Record]:
    return st.session_state.setdefault("records", [])


def add(new: list[Record]) -> int:
    """Append up to the session cap; returns how many were kept."""
    kept = new[:MAX_ROWS - len(records())]
    records().extend(kept)
    return len(kept)


def render_import() -> None:
    st.caption("檔案一選就送到伺服器；只放紀錄欄位，請勿放入任何金額。")
    upload = st.file_uploader("匯入紀錄檔（JSON 或 CSV，上限 1 MB、1,000 列）",
                              type=["json", "csv"], max_upload_size=1, key="import_file")
    if upload is not None and st.button("匯入這個檔案"):
        valid, errors = parse_upload(upload.name, upload.getvalue())
        st.session_state["import_report"] = (add(valid), len(valid), errors)
        st.rerun()
    if report := st.session_state.get("import_report"):
        kept, valid_count, errors = report
        st.info(f"上次匯入：成功 {kept} 筆，問題 {len(errors)} 項。")
        if kept < valid_count:
            st.warning(f"本工作階段最多保存 {MAX_ROWS} 筆，有 {valid_count - kept} 筆未匯入。")
        if errors:
            more = len(errors) - SHOWN_ERRORS
            st.error("\n".join(f"- {e}" for e in errors[:SHOWN_ERRORS])
                     + (f"\n- 另有 {more} 項未列出" if more > 0 else ""))


def _clear() -> None:
    st.session_state["records"] = []
    st.session_state.pop("import_report", None)
    st.session_state.pop("saved_result", None)


def render() -> None:
    st.subheader("我的紀錄")
    st.caption("已在這台裝置的瀏覽器記住（不跨裝置；在「設定」頁關閉或清除）。"
               if st.session_state.get("persist_on") else
               "只存在這次瀏覽的工作階段，重新整理或離開後就會消失；需要保存請下載，"
               "或到「設定」頁開啟「在這台裝置記住設定與紀錄」。")
    rows = records()
    if rows:
        bought = sum(bool(r.get("bought")) for r in rows)
        if bought:
            st.info(f"有 {bought} 筆已購紀錄，到「我的購號」頁看核對結果。")
        st.dataframe([{
            "彩種": GAME_NAMES[r["game"]],
            "第一區": " ".join(f"{x:02d}" for x in r["main"]),
            "第二區": "" if r["second"] is None else f"{r['second']:02d}",
            "種子": "" if r["seed"] is None else str(r["seed"]),
            "上期來源": {"user": USER_INPUT, "daily": "每日來源"}.get(r["previous_source"] or "",
                                                              r["previous_source"] or ""),
        } for r in rows], hide_index=True)
        st.download_button("下載 JSON（含產生設定）", to_json(rows), "lotto_records.json",
                           "application/json", on_click="ignore")
        # BOM so that spreadsheet programs read UTF-8
        st.download_button("下載 CSV", to_csv(rows).encode("utf-8-sig"), "lotto_records.csv",
                           "text/csv", on_click="ignore")
        st.caption(DOWNLOAD_HINT)
        st.button("清除本次紀錄", on_click=_clear)
    else:
        st.write("目前沒有紀錄。")
    render_import()

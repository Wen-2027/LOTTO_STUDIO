"""Records section. The server keeps the data in st.session_state only (no cache, no files);
an opt-in copy in the visitor's browser is device_store's."""
from __future__ import annotations

import streamlit as st

from .attribution import export_notes
from .records import (MAX_ROWS, Record, not_held, parse_upload, research_text, to_csv,
                      to_json)
from .texts import DOWNLOAD_HINT, GAME_NAMES, USER_INPUT

SHOWN_ERRORS = 100


def records() -> list[Record]:
    return st.session_state.setdefault("records", [])


def add(new: list[Record]) -> int:
    """Append up to the session cap; returns how many were kept."""
    kept = new[:MAX_ROWS - len(records())]
    records().extend(kept)
    return len(kept)


def of_game(game: str) -> tuple[list[Record], int]:
    """The records of one game and how many are of the other; says so when there are none."""
    rows = records()
    mine = [r for r in rows if r["game"] == game]
    if not mine:
        st.info(f"目前沒有可對的{GAME_NAMES[game]}紀錄。請在策略選號頁「存入我的紀錄」，或在下方匯入。")
    return mine, len(rows) - len(mine)


def import_file(name: str, data: bytes) -> None:
    """Add what the file holds and the session does not (records.not_held); keep the report."""
    valid, errors = parse_upload(name, data)
    new = not_held(records(), valid)
    kept = add(new)
    st.session_state["import_report"] = (kept, len(valid) - len(new), len(new) - kept, errors)


def render_import() -> None:
    st.caption("檔案一選就送到伺服器；只放紀錄欄位，請勿放入任何金額。")
    upload = st.file_uploader("匯入紀錄檔（JSON 或 CSV，上限 1 MB、1,000 列）",
                              type=["json", "csv"], max_upload_size=1, key="import_file")
    st.caption("「我的紀錄」已有的相同紀錄會略過；同一個檔案裡本來就相同的幾列，照檔案裡的筆數保留。"
               "CSV 不含產生設定、購買標記與研究排除（研究排除只附在紀錄之後的說明列，"
               "匯入時不讀回），只比對其餘欄位。")
    if upload is not None and st.button("匯入這個檔案"):
        import_file(upload.name, upload.getvalue())
        st.rerun()
    if report := st.session_state.get("import_report"):
        kept, skipped, left_out, errors = report
        st.info(f"上次匯入：成功 {kept} 筆，略過已有的紀錄 {skipped} 筆，問題 {len(errors)} 項。")
        if left_out:
            st.warning(f"本工作階段最多保存 {MAX_ROWS} 筆，有 {left_out} 筆未匯入。")
        if errors:
            more = len(errors) - SHOWN_ERRORS
            st.error("\n".join(f"- {e}" for e in errors[:SHOWN_ERRORS])
                     + (f"\n- 另有 {more} 項未列出" if more > 0 else ""))


def _clear() -> None:
    st.session_state["records"] = []
    st.session_state.pop("import_report", None)
    st.session_state.pop("saved_result", None)
    st.session_state.pop("save_report", None)
    st.session_state.pop("confirm_clear", None)


def _ask_clear() -> None:
    st.session_state["confirm_clear"] = len(records())


def _keep() -> None:
    st.session_state.pop("confirm_clear", None)


def _clear_button(count: int) -> None:
    """The first press only asks (T-149). The question holds for the records it was asked
    about: a changed count withdraws it."""
    if st.session_state.get("confirm_clear") != count:
        _keep()
        st.button("清除本次紀錄", on_click=_ask_clear)
        return
    copy = "，這台裝置瀏覽器裡保存的紀錄也會一起清掉" if st.session_state.get("persist_on") else ""
    st.warning(f"確定要清除這 {count} 筆紀錄嗎？清除後無法復原{copy}。需要保存請先下載。")
    with st.container(horizontal=True):
        st.button("確定清除", on_click=_clear)
        st.button("取消", on_click=_keep)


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
        researched = any(r.get("research") for r in rows)  # the column only when needed
        st.dataframe([{
            **({"排除來源": research_text(r) or "手動或無"} if researched else {}),
            "彩種": GAME_NAMES[r["game"]],
            **({"已購期別": r.get("draw_period", "")} if bought else {}),
            "第一區": " ".join(f"{x:02d}" for x in r["main"]),
            "第二區": "" if r["second"] is None else f"{r['second']:02d}",
            "種子": "" if r["seed"] is None else str(r["seed"]),
            "上期來源": {"user": USER_INPUT, "daily": "每日來源", "history": "歷史資料"}.get(
                r["previous_source"] or "", r["previous_source"] or ""),
        } for r in rows], hide_index=True)
        notes = export_notes(rows)
        st.download_button("下載 JSON（含產生設定）", to_json(rows, notes), "lotto_records.json",
                           "application/json", on_click="ignore")
        # BOM so that spreadsheet programs read UTF-8
        st.download_button("下載 CSV", to_csv(rows, notes).encode("utf-8-sig"), "lotto_records.csv",
                           "text/csv", on_click="ignore")
        st.caption(DOWNLOAD_HINT)
        if notes:
            st.caption("下載的檔案附資料來源顯名（CSV 附在紀錄之後的幾列）。")
        _clear_button(len(rows))
    else:
        st.write("目前沒有紀錄。")
    render_import()

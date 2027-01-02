"""Page frame: navigation, pages and the fixed footer."""
from __future__ import annotations

import streamlit as st

from . import (deploy_data, device_store, local_data, pages, panel, passkey_probe,
               records_view, remote, selection, url_settings)
from .texts import FOOTER, LOCAL_DATA_NOTICE, NO_DATA_NOTICE
from .widgets import init

def _bought_page() -> None:
    from . import bought_view, prize_view  # on first use: not paid for at cold start (T-96)

    def below() -> tuple[str, ...]:
        st.divider()
        # the history prize check is not needed day to day (D-109): kept, off the navigation
        if st.toggle("顯示歷史對獎（單期與批次）", key=init("w_show_prize", False)):
            return prize_view.render()  # draws its own import control
        records_view.render_import()
        return ()

    bought_view.render(below)  # one attribution box under both (T-194)


PAGES = {
    "策略選號": selection.render,
    "歷史統計": pages.statistics,
    "策略回測": pages.backtest,
    "我的購號": _bought_page,
    "資料健康": pages.data_health,
    "設定": panel.render_settings,
}

# Streamlit's tallest button is 2.5rem, 37.5 px here. Streamlit sets columns side by side
# above 640px, which a phone reaches in desktop-site mode and in some in-app browsers; an
# upright touch screen or a narrow window gets one column. The rules hold no input: should
# Streamlit rename a class or test id, sizes and columns fall back to its own.
TOUCH_STYLE = """<style>
/* Streamlit widens a multiselect's input only while focused; beside long chips it wraps,
   and on blur the box shrinks and what is below moves away from the press (T-208) */
[data-testid="stMultiSelect"] input { min-width: 3rem; }
@media (max-width: 640px), (pointer: coarse) {
  /* the theme's 15px makes captions 13px: 16px gives 16px body and 14px small print (T-229) */
  :root { font-size: 16px; }
  .stButton button, .stDownloadButton button, .st-key-w_page button,
  [data-testid="stButtonGroup"] button, [data-testid="stFileUploader"] button,
  [data-testid="stExpander"] summary { min-height: 44px; }
  [data-testid="stNumberInputContainer"] { min-height: 46px; }
  [data-testid="stSelectbox"] [role="group"],
  [data-testid="stMultiSelect"] [role="group"] { min-height: 46px; }
  [data-testid="stNumberInputContainer"] button { min-width: 44px; align-self: stretch; }
  [data-testid="stRadioOption"], [data-testid="stCheckbox"] label {
    display: flex; align-items: center; min-height: 44px; }
  [data-testid="stTextInputRootElement"] { min-height: 46px; }
  [data-testid="stTextInputRootElement"] input { align-self: stretch; }
  [data-testid="stSlider"] [role="group"] > div:first-child { min-height: 44px; }
  [data-testid="stMultiSelect"] button[aria-label="Clear all"] {
    min-width: 44px; min-height: 44px; }
  /* a chosen item's remove button is 14x7 px, the toast's close button 14px; a long
     label (a saved record) then wraps instead of losing its last numbers */
  [data-testid="stMultiSelect"] [data-tag] { min-height: 44px; height: auto; }
  [data-testid="stMultiSelect"] [data-tag] > span { white-space: normal; }
  [data-testid="stMultiSelect"] [data-tag] button, [data-testid="stToast"] button {
    min-width: 44px; min-height: 44px; }
  /* the 15px "?" only: 44px of hit area, mostly upward, clear of the field below */
  [data-testid="stTooltipIcon"] button[aria-label^="Help for"] {
    box-sizing: content-box; width: 15px; height: 15px;
    padding: 21.5px 14.5px 7.5px; margin: -21.5px -14.5px -7.5px; }
  /* a data table's toolbar stays on a touch screen with 24px buttons: 44px of hit area,
     10px above and below; further up the button's own tooltip takes the tap. The room
     above the table keeps the wider toolbar off the text before it */
  [data-testid="stElementContainer"]:has([data-testid="stDataFrame"]) { margin-top: 20px; }
  [data-testid="stElementContainer"]:has([data-testid="stDataFrame"])
    [data-testid="stElementToolbar"] button { min-width: 44px; position: relative; }
  [data-testid="stElementContainer"]:has([data-testid="stDataFrame"])
    [data-testid="stElementToolbar"] button::after {
    content: ""; position: absolute; inset: -10px 0; }
  /* the fixed bar of every touch screen (a phone on its side, a tablet: T-251, T-268) and of a
     narrow window */
  [data-testid="stBottomBlockContainer"] { padding-top: 8px; padding-bottom: 16px; }
  [data-testid="stBottom"] p { font-size: 0.875rem; line-height: 1.35; }
  [data-testid="stBottom"] [data-testid="stElementContainer"]:has(button) {
    width: 104px !important; flex: 0 0 104px !important; }
  [data-testid="stBottom"] a { display: inline-flex; align-items: center;
    min-height: 44px; min-width: 44px; }
  /* T-243: beside the button the summary wrapped in a narrow column, above the links.
     Now the links sit beside the button and the summary takes the whole width below */
  [data-testid="stBottom"] [data-testid="stHorizontalBlock"] { row-gap: 4px; flex-wrap: wrap; }
  [data-testid="stBottom"] [data-testid="stHorizontalBlock"] > [data-testid="stLayoutWrapper"],
  [data-testid="stBottom"] [data-testid="stHorizontalBlock"] [data-testid="stVerticalBlock"] {
    display: contents; }
  [data-testid="stBottom"] [data-testid="stVerticalBlock"]
    [data-testid="stHorizontalBlock"] [data-testid="stVerticalBlock"]
    > [data-testid="stElementContainer"] { order: 1; flex: 1 1 0; min-width: 0; }
  [data-testid="stBottom"] [data-testid="stVerticalBlock"]
    [data-testid="stHorizontalBlock"] [data-testid="stVerticalBlock"]
    > [data-testid="stElementContainer"]:first-child { order: 2; flex: 0 0 100%;
    /* T-35: a long summary grew the bar over a quarter of a phone. Two and a half lines
       show, the cut one telling there is more; the rest is read by scrolling inside */
    max-height: 47px; overflow-y: auto; overscroll-behavior: contain; }
  /* the text's own bottom margin would scroll as 16px of blank */
  [data-testid="stBottom"] [data-testid="stVerticalBlock"]
    [data-testid="stHorizontalBlock"] [data-testid="stVerticalBlock"]
    > [data-testid="stElementContainer"]:first-child
    :is([data-testid="stMarkdownContainer"], p) { margin-bottom: 0; }
}
@media (max-width: 900px), (pointer: coarse) and (orientation: portrait) {
  [data-testid="stColumn"] { flex: 1 1 100% !important; min-width: 100% !important; }
}
@media print { [data-testid="stBottom"] { display: none; } }
</style>"""


def keep_widget_values() -> None:
    """Streamlit drops the state of widgets not drawn in a run; re-assigning keeps it.

    Buttons and file uploaders refuse assignment, so their keys never start with ``w_`` (T-127).
    """
    for key in list(st.session_state):
        if isinstance(key, str) and key.startswith("w_"):
            st.session_state[key] = st.session_state[key]


def main() -> None:
    with local_data.one_run():  # each game's data is parsed once per run (T-166)
        _page()


def _page() -> None:
    st.set_page_config(page_title="LOTTO STUDIO", layout="wide")
    if passkey_probe.requested():  # temporary probe: nothing else of the app runs
        passkey_probe.render()
        return
    st.html(TOUCH_STYLE)
    keep_widget_values()
    st.title("LOTTO STUDIO")
    st.caption(FOOTER)  # also at the foot; here so that it is on the first screen
    if deploy_data.configured():
        st.caption("開獎資料只取自部署設定的私人來源，不需輸入；是否已載入，以各頁的資料狀態為準。")
    elif local_data.remote():
        remote.panel()
    else:
        st.info(LOCAL_DATA_NOTICE if local_data.configured() else NO_DATA_NOTICE)
    url_settings.begin()  # before the stored copy: the address wins
    device_store.begin()
    offered = dict(PAGES)
    if pages.research_enabled():
        offered[pages.RESEARCH_PAGE] = pages.research
    page = st.segmented_control("頁面", list(offered), required=True, wrap=True, size="large",
                                key=init("w_page", next(iter(offered))), label_visibility="collapsed")
    # a reconnecting browser may bring a page that is no longer offered: the control gives None
    page = page or next(iter(offered))
    offered[page]()
    if page == "設定":
        url_settings.controls()
        device_store.controls()
    st.divider()
    st.caption(FOOTER)
    device_store.sync()  # last: what this run changed is what gets saved

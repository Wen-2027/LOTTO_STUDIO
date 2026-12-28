"""Temporary WebAuthn PRF feasibility probe, shown only with ?probe=passkey.

Approved by L-A00 (Issue #1 comment 8139292526) as a technical check only: it uses its own
test passkey, no product secret or data, and nothing comes back to the server. To remove it:
delete this file and passkey_probe.js, the branch in app.main(), its tests, the line in
UI_UX and the allowlist entry in tools/check_repo.py.
"""
from __future__ import annotations

from pathlib import Path

import streamlit as st

PARAM, VALUE = "probe", "passkey"
_JS = Path(__file__).with_name("passkey_probe.js").read_text("utf-8")
_HTML = """
<section aria-label="通行密鑰探測">
  <h2>通行密鑰探測（臨時）</h2>
  <p>只測試這台裝置能否用通行密鑰取得固定的測試值（PRF）。不使用任何產品密鑰或資料，<!--
    -->結果只留在本頁，不送回伺服器。</p>
  <p>驗證時用手機 PIN 或螢幕鎖即可；本頁不會要您輸入密碼。</p>
  <h3>第一台裝置</h3>
  <button id="create" type="button">1. 建立測試通行密鑰</button>
  <button id="check" type="button">2. 驗證並比對結果</button>
  <h3>第二台裝置（或重新整理後）</h3>
  <p>通行密鑰同步到第二台後，第二台只按此鈕（不建立新密鑰）。兩台比對碼相同，代表可跨裝置使用。<!--
    -->密鑰位置若是「另一台裝置」，是掃碼借用第一台，不代表已同步。</p>
  <button id="compare" type="button">比對</button>
  <h3>測完清除</h3>
  <p>全部比對完再清除。按鈕清不掉時，請到密碼管理器刪除「LOTTO 探測（可刪）」通行密鑰。</p>
  <button id="clean" type="button">清除測試通行密鑰</button>
  <p id="message" role="status"></p>
  <h3>探測紀錄</h3>
  <p><strong id="verdict" role="status"></strong></p>
  <ul id="record"></ul>
  <p>紀錄含本站網址，截圖請勿貼到公開處。</p>
</section>
"""
_CSS = """
section, h2, h3, p, ul, li, strong, button {
  font-family: var(--st-font); line-height: 1.5; color: var(--st-text-color);
  box-sizing: border-box; }
section { max-width: 44rem; overflow-wrap: anywhere; }
h2 { font-size: 1.25rem; margin: 0 0 .5rem; }
h3 { font-size: 1rem; margin: 1.25rem 0 .25rem; }
p { margin: .25rem 0; }
ul { margin: .5rem 0; padding-left: 1.25rem; }
button { font-size: 1rem; min-height: 44px; min-width: 44px; padding: .25rem .75rem;
  margin: .25rem .5rem .25rem 0; border-radius: .5rem; cursor: pointer;
  border: 1px solid color-mix(in srgb, var(--st-text-color) 55%, transparent);
  background: var(--st-secondary-background-color); }
button:disabled { opacity: .5; cursor: default; }
button:focus-visible { outline: 3px solid var(--st-primary-color); outline-offset: 2px; }
"""


def requested() -> bool:
    """Off unless the address asks for exactly this probe."""
    return st.query_params.get(PARAM) == VALUE


def render() -> None:
    """The whole page. No callback and no data: the component never answers the server."""
    st.components.v2.component("lotto_passkey_probe", html=_HTML, css=_CSS, js=_JS)(
        key="passkey_probe")

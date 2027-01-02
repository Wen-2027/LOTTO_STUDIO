"""A button that puts a text this page already shows on the clipboard (L-A00 8303189461).

Streamlit's own copy buttons are off (client.disableDataExport, T-193): they would copy whole
tables without the attribution of SPEC 8.4. This one copies only the text it is given, in the
browser; the component never answers the server.
"""
from __future__ import annotations

from pathlib import Path

import streamlit as st

_JS = Path(__file__).with_name("copy_button.js").read_text("utf-8")
_HTML = '<button type="button">複製更新摘要</button><p role="status"></p>'
_CSS = """
button, p { font-family: var(--st-font); color: var(--st-text-color); }
button { width: 100%; min-height: 44px; font-size: 1rem; cursor: pointer;
  border-radius: .5rem; background: var(--st-secondary-background-color);
  border: 1px solid color-mix(in srgb, var(--st-text-color) 55%, transparent); }
button:focus-visible { outline: 3px solid var(--st-primary-color); outline-offset: 2px; }
p { margin: .25rem 0 0; min-height: 1.5em; line-height: 1.5; }
"""


def render(text: str, key: str) -> None:
    st.components.v2.component("lotto_copy_text", html=_HTML, css=_CSS, js=_JS)(
        data={"text": text}, key=key)

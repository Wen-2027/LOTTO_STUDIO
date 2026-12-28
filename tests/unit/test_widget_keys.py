"""T-127: a key starting with ``w_`` is re-assigned on every run (app.keep_widget_values),
and Streamlit refuses that for buttons and file uploaders. Read from the real sources."""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

UI = Path(__file__).resolve().parents[2] / "src" / "lotto_studio" / "ui"
UNSETTABLE = {"button", "download_button", "form_submit_button", "file_uploader", "data_editor",
              "link_button", "chat_input", "camera_input", "audio_input"}


def keys() -> list[tuple[str, int, str]]:
    """(file, line, key expression) of every unsettable widget that has a key."""
    found = []
    for path in sorted(UI.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") in UNSETTABLE:
                found += [(path.name, node.lineno, ast.unparse(k.value))
                          for k in node.keywords if k.arg == "key"]
    return found


def _press() -> None:
    import streamlit as st

    from lotto_studio.ui.app import keep_widget_values
    keep_widget_values()
    st.button("執行", key=st.session_state["name"])


class WidgetKeyTest(unittest.TestCase):
    def test_no_unsettable_widget_is_kept_across_runs(self):
        found = keys()
        self.assertTrue(any(name == "backtest_view.py" for name, _, _ in found))
        for name, line, key in found:
            self.assertNotRegex(key, r"^f?['\"]w_", f"{name}:{line}")

    def test_the_long_backtest_button_survives_the_next_run(self):
        key = next(k for name, _, k in keys() if name == "backtest_view.py" and "batch" in k)
        app = AppTest.from_function(_press)
        app.session_state["name"] = ast.literal_eval(key)
        app.run()
        app.button[0].click().run()
        app.run()
        self.assertEqual(list(app.exception), [])


if __name__ == "__main__":
    unittest.main()

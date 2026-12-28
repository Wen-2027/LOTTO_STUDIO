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


def _capped() -> None:
    from lotto_studio.ui.widgets import capped_input, init
    capped_input("注數", "注數（上限 8）", 1, 8, init("w_capped", 5))


class CappedInputTest(unittest.TestCase):
    """T-122: a number above the limit is brought back and said, not left red on screen."""

    def test_a_larger_number_is_brought_back_to_the_limit(self):
        app = AppTest.from_function(_capped).run()
        self.assertEqual((app.number_input[0].value, len(app.caption)), (5, 0))
        app.number_input[0].set_value(9).run()
        self.assertEqual(app.number_input[0].value, 8)
        self.assertEqual([c.value for c in app.caption], ["注數已調整為目前上限 8。"])
        app.run()
        self.assertEqual((app.number_input[0].value, len(app.caption)), (8, 0))

    def test_a_smaller_number_is_raised_to_the_limit(self):
        """T-142: the box has no min of its own, or the browser would keep the number back."""
        app = AppTest.from_function(_capped).run()
        app.number_input[0].set_value(0).run()
        self.assertEqual(app.number_input[0].value, 1)
        self.assertEqual([c.value for c in app.caption], ["注數已調整為下限 1。"])
        app.run()
        self.assertEqual((app.number_input[0].value, len(app.caption)), (1, 0))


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

"""T-97: what a new session (reload, restart, wake from sleep) keeps; README says the same.

The server keeps nothing: only the copy in the browser (T-86, opt-in) brings anything back.
No draws or purchases are built (D-089). A real browser's reconnect is not run here.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(ROOT / "streamlit_app.py")
# set by the user or computed in a session, and absent from the copy in the browser
NOT_KEPT = {"w_page": "設定", "w_layer": "advanced", "w_seed": "7", "w_show_prize": True,
            "w_bt_way": "long", "w_bt_seed": 9}
COMPUTED = ("last_result", "saved_result", "backtest_result", "backtest_batch",
            "backtest_runs", "research_state", "pass_cache", "selection_settings")


def copy_of_session(values: dict) -> None:
    import streamlit as st

    from lotto_studio.ui import device_store

    for key, value in values.items():
        st.session_state[key] = value
    st.session_state["out"] = device_store._text()


def restore(text: str, mine: dict) -> None:
    import streamlit as st

    from lotto_studio.ui import device_store

    if "restored" not in st.session_state:
        st.session_state["restored"] = True
        for key, value in mine.items():
            st.session_state[key] = value
        device_store.receive({"value": text})
    device_store.begin()
    device_store.sync()


def run(function, *args) -> AppTest:
    app = AppTest.from_function(function, args=args, default_timeout=180).run()
    assert not app.exception, [e.value for e in app.exception]
    return app


def stored(values: dict) -> str:
    return run(copy_of_session, values).session_state["out"]


class NewSessionTest(unittest.TestCase):
    def test_a_new_session_starts_without_the_result_and_records_of_another(self) -> None:
        first = AppTest.from_file(APP, default_timeout=180).run()
        next(b for b in first.button if b.label == "產生號碼").click().run()
        next(b for b in first.button if b.label == "存入我的紀錄").click().run()
        self.assertTrue(first.session_state["records"])
        second = AppTest.from_file(APP, default_timeout=180).run()
        self.assertFalse(second.exception)
        self.assertEqual(second.session_state["records"], [])
        self.assertNotIn("last_result", second.session_state)

    def test_no_streamlit_cache_outlives_a_session(self) -> None:
        for path in (ROOT / "src").rglob("*.py"):
            text = path.read_text("utf-8")
            for word in ("st.cache_data", "st.cache_resource"):
                self.assertNotIn(word, text, path.name)


class CopyTest(unittest.TestCase):
    def test_the_copy_brings_back_settings_and_records_only(self) -> None:
        text = stored({**NOT_KEPT, "w_m": 3})
        self.assertEqual(set(json.loads(text)), {"format", "version", "game", "profiles",
                                                 "tails", "scope", "records"})
        app = run(restore, text, {})
        self.assertEqual(app.session_state["w_m"], 3)
        for key in (*NOT_KEPT, *COMPUTED):
            self.assertNotIn(key, app.session_state, key)

    def test_a_setting_changed_first_stops_saving_and_leaves_the_copy(self) -> None:
        app = run(restore, stored({"w_m": 3}), {"w_m": 2})
        self.assertEqual((app.session_state["w_m"], app.session_state["persist_on"]), (2, False))
        element, = app.get("bidi_component")
        self.assertEqual(json.loads(element.proto.json)["op"], "idle")  # no write, no clear
        self.assertTrue(any("設定已先改過" in i.value for i in app.info))


if __name__ == "__main__":
    unittest.main()

"""T-97: what a new session (reload, restart, wake from sleep) keeps; README says the same.

The server keeps nothing: only the copy in the browser (T-86, opt-in) brings anything back.
No draws or purchases are built (D-089). A page that reconnects without reload (T-114, T-116)
is stood in for by handing one app's widget values to a new one; no browser or socket runs.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from streamlit.testing.v1 import AppTest  # noqa: E402

from lotto_studio.ui.texts import CUSTOM_WINDOW  # noqa: E402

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


def address_of(values: dict) -> None:
    import streamlit as st

    from lotto_studio.ui import url_settings

    for key, value in values.items():
        st.session_state[key] = value
    st.session_state["out"] = url_settings.encode(url_settings.snapshot(False))


def run(function, *args) -> AppTest:
    app = AppTest.from_function(function, args=args, default_timeout=180).run()
    assert not app.exception, [e.value for e in app.exception]
    return app


def stored(values: dict) -> str:
    return run(copy_of_session, values).session_state["out"]


def page_with_reply() -> None:
    """The whole app; `reply` is delivered first, as the component's callback would be."""
    import streamlit as st

    from lotto_studio.ui import device_store
    from lotto_studio.ui.app import main

    if "reply" in st.session_state:
        device_store.receive(st.session_state.pop("reply"))
    main()


def old_page(function=None, **values) -> AppTest:
    """A page as the browser still shows it after its session is gone."""
    app = fresh(function)
    for key, value in values.items():
        app.session_state[key] = value
    return app.run()


def reconnect(old: AppTest, new: AppTest, tap: str | None = None) -> AppTest:
    """The first run of a new session: the old page's values, with `tap` as the page tapped."""
    states = old._tree.get_widget_states()
    sent = [s for s in states.widgets if s.WhichOneof("value")]  # a browser sends no empty one
    del states.widgets[:]
    states.widgets.extend(sent)
    for state in states.widgets:
        if tap and state.id.endswith("-w_page"):
            state.string_array_value.data[:] = [tap]
    new._run(states)
    assert not new.exception, [e.value for e in new.exception]
    return new


def fresh(function=None) -> AppTest:
    if function:
        return AppTest.from_function(function, default_timeout=180)
    return AppTest.from_file(APP, default_timeout=180)


def component_op(app: AppTest) -> str:
    element, = app.get("bidi_component")
    return json.loads(element.proto.json)["op"]


class ReconnectTest(unittest.TestCase):
    def test_the_first_tap_on_a_page_is_not_lost(self) -> None:
        app = reconnect(old_page(), fresh(), tap="設定")
        self.assertEqual(app.session_state["w_page"], "設定")
        self.assertIn("設定", [h.value for h in app.header])

    def test_a_page_tap_keeps_the_settings_of_the_page_left(self) -> None:
        # choices, lists, sliders and pills are labels or arrays in the browser, not values
        shown = {"w_layer": "advanced", "w_game": "P", "w_mode": "strict", "w_m": 3,
                 "w_include_scope": "each", "w_P_include": [7], "w_P_include2": [2],
                 "w_P_exclude": [11], "w_P_tails": [3], "w_P_S03_range": (90, 140),
                 "w_P_S01_beta": 1.5, "w_P_S05_big": [3], "w_P_S06_Wsel": 100}
        old = old_page(**shown)
        for page in ("設定", "歷史統計"):
            app = reconnect(old, fresh(), tap=page)
            app.run()
            self.assertFalse(app.exception)
            for key, value in shown.items():
                self.assertEqual(app.session_state[key], value, f"{page} {key}")

    def test_a_page_no_longer_offered_opens_the_first_one(self) -> None:
        app = reconnect(old_page(), fresh(), tap="已經沒有的頁")
        self.assertIn("選號設定", [h.value for h in app.header])

    def test_what_is_on_screen_stays_on_screen(self) -> None:
        # advanced layer: range and single sliders, pills, two switched-off cards
        shown = {"w_layer": "advanced", "w_game": "P", "w_h4": False, "w_m": 8,
                 "w_mode": "strict", "w_P_include": [7], "w_P_S03_range": (90, 140),
                 "w_P_S01_beta": 1.5, "w_P_S02_enabled": False, "w_P_S05_enabled": False,
                 "w_P_S06_Wsel": CUSTOM_WINDOW, "w_P_S06_Wcustom": 70}
        old = old_page(**shown)
        app = reconnect(old, fresh())
        for key, value in shown.items():
            self.assertEqual(app.session_state[key], value, key)
        # a switched-off card: its parameters are the defaults, not the widgets' minimum
        for key in ("w_P_S02_range", "w_P_S05_big", "w_P_S05_tau"):
            self.assertEqual(app.session_state[key], old.session_state[key], key)
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["w_m"], 8)

    def test_a_copy_being_saved_is_completed_not_refused(self) -> None:
        text = stored({"w_game": "P", "w_m": 3, "w_L_include": [7]})
        app = reconnect(old_page(page_with_reply, w_game="P", w_m=4), fresh(page_with_reply))
        app.session_state["reply"] = {"value": text, "saving": True}
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["w_m"], 4)  # changed by the first action: kept
        self.assertEqual(app.session_state["w_L_include"], [7])  # not on screen: restored
        self.assertTrue(app.session_state["persist_on"])
        self.assertFalse(any("設定已先改過" in i.value for i in app.info))
        self.assertEqual(component_op(app), "confirm")

    def test_a_page_that_was_not_saving_does_not_overwrite_the_copy(self) -> None:
        app = reconnect(old_page(page_with_reply, w_m=2), fresh(page_with_reply))
        app.session_state["reply"] = {"value": stored({"w_m": 3}), "saving": False}
        app.run()
        self.assertEqual((app.session_state["w_m"], component_op(app)), (2, "idle"))
        self.assertTrue(any("設定已先改過" in i.value for i in app.info))

    def test_settings_held_for_an_address_stay_held(self) -> None:
        # opened from an address without numbers, the stored number restored beside it
        link = run(address_of, {"w_m": 4}).session_state["out"]
        old = old_page(page_with_reply, w_m=4, w_L_include=[7])
        app = fresh(page_with_reply)
        app.query_params["cfg"] = link
        reconnect(old, app)
        app.session_state["reply"] = {"value": stored({"w_m": 3, "w_L_include": [7]}),
                                      "saving": True}
        app.run()
        self.assertFalse(app.exception)
        held = app.session_state["persist_held"]["profiles"]["L"]
        self.assertEqual(json.loads(held)["m"], 3)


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

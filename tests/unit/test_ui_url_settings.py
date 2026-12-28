"""T-89: the selection settings in the address. Records are the engine's own tickets; no draws (D-089).

Bookmarking, the address bar and history need a real browser and are not tested here.
"""
from __future__ import annotations

import base64
import json
import sys
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from streamlit.testing.v1 import AppTest  # noqa: E402

from lotto_studio.domain.conditions import CONDITION_IDS, DEFAULT_RELAX_ORDER  # noqa: E402
from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.ui import device_store, records, url_settings  # noqa: E402
from lotto_studio.ui.profile import ProfileError  # noqa: E402
from lotto_studio.ui.texts import CUSTOM_WINDOW  # noqa: E402

APP = str(ROOT / "streamlit_app.py")
ORDER = [*DEFAULT_RELAX_ORDER[1:], DEFAULT_RELAX_ORDER[0]]
CHOSEN = {"w_game": "P", "w_m": 3, "w_mode": "strict", "w_h4": False, "w_h6": False,
          "relax_order": ORDER, "w_include_scope": "each",
          "w_P_include": [3], "w_P_exclude": [1], "w_P_include2": [2], "w_P_exclude2": [5],
          "w_P_tails": [7], "w_P_S03_enabled": False,
          "w_L_exclude": [11, 12], "w_L_tails": [0, 9], "w_L_S02_locked": True,
          "w_L_S02_range": (1, 3), "w_L_S06_Wsel": CUSTOM_WINDOW, "w_L_S06_Wcustom": 77}
NUMBER_KEYS = ("w_P_include", "w_P_exclude", "w_P_include2", "w_P_exclude2", "w_P_tails",
               "w_L_exclude", "w_L_tails")
SETTINGS = {key: value for key, value in CHOSEN.items() if key not in NUMBER_KEYS}


def app_with(query: dict[str, str] | None = None, **state: object) -> AppTest:
    app = AppTest.from_file(APP, default_timeout=180)
    app.query_params.update(query or {})
    for key, value in state.items():
        app.session_state[key] = value
    app.run()
    assert not app.exception, [e.value for e in app.exception]
    return app


def settings_page(app: AppTest) -> AppTest:
    return app.segmented_control(key="w_page").set_value("設定").run()


def button(app: AppTest, label: str):
    return next(b for b in app.button if b.label == label)


def param(app: AppTest, name: str = url_settings.PARAM) -> str | None:
    value = app.query_params.get(name)  # AppTest: a list once the script has run
    return value[0] if isinstance(value, list) else value


def tick(app: AppTest):
    return next(c for c in app.checkbox if c.label == url_settings.NUMBERS_LABEL)


def made_link(numbers: bool = False, /, **state: object) -> str:
    """The address value the button makes, for settings already in the session."""
    app = settings_page(app_with(**state))
    if numbers:
        tick(app).check().run()
    button(app, url_settings.MAKE_LABEL).click().run()
    assert not app.exception, [e.value for e in app.exception]
    return param(app)


def opened_info(app: AppTest) -> list[str]:
    return [i.value for i in app.info if i.value.startswith(url_settings.OPENED)]


def payload(value: str) -> dict:
    body = value.partition(".")[2]
    return json.loads(zlib.decompress(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))))


class RoundTripTest(unittest.TestCase):
    value: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.value = made_link(True, **CHOSEN)

    def test_both_games_come_back_and_the_address_stays_until_a_change(self) -> None:
        app = app_with({"cfg": self.value, "probe": "other"})
        state = app.session_state
        for key, want in CHOSEN.items():
            if not key.startswith("w_L_S06"):  # a window of 77 is checked below
                self.assertEqual(state[key], want, key)
        self.assertEqual((state["w_L_S06_Wsel"], state["w_L_S06_Wcustom"]), (CUSTOM_WINDOW, 77))
        self.assertEqual(opened_info(app), [url_settings.OPENED + url_settings.DROPPED])
        settings_page(app)
        self.assertEqual(param(app), self.value)  # nothing changed: a reload gives the same
        self.assertEqual(state["w_m"], 3)
        app.segmented_control(key="w_page").set_value("策略選號").run()
        app.number_input(key="w_m").set_value(2).run()
        self.assertIsNone(param(app))  # so a reload cannot bring the old settings back
        self.assertEqual(param(app, "probe"), "other")
        app.run()
        self.assertEqual(app.session_state["w_m"], 2)
        self.assertEqual(opened_info(app), [])

    def test_only_settings_are_in_it(self) -> None:
        rows = records.from_result({"game": "L", "m": 2, "seed": 4},
                                   generate({"game": "L", "m": 2, "seed": 4}))
        value = made_link(True, **CHOSEN, w_seed="3141592653", records=rows)
        data = payload(value)
        self.assertEqual(set(data), {"g", "p", "t", "s"})
        for code, profile in data["p"].items():
            self.assertEqual(profile["game"], code)
            self.assertLessEqual(set(profile), {
                "schema", "version", "game", "mode", "m", "h4_disjoint", "h6_second_disjoint",
                "conditions", "relax_order", "include", "exclude", "include_second",
                "exclude_second", "include_scope"})
            self.assertEqual(set(profile["conditions"]), set(CONDITION_IDS))
        self.assertNotIn("3141592653", json.dumps(data))
        self.assertEqual(value, self.value)  # neither the seed nor the records changed a thing
        self.assertLess(len(value), url_settings.MAX_VALUE // 2)

    def test_no_chosen_or_excluded_number_goes_in_unless_ticked(self) -> None:
        app = settings_page(app_with(**CHOSEN))
        self.assertFalse(tick(app).value)
        self.assertEqual([w.value for w in app.warning if w.value == url_settings.EXPOSED],
                         [url_settings.EXPOSED])
        button(app, url_settings.MAKE_LABEL).click().run()
        value = param(app)
        data = payload(value)
        self.assertEqual(set(data), {"g", "p", "s"})
        for profile in data["p"].values():
            self.assertEqual(profile["version"], 1)
            self.assertFalse(set(profile) & {"include", "exclude", "include_second",
                                             "exclude_second", "include_scope"})
        # the same address with and without numbers: it does not even tell that there are any
        self.assertEqual(value, made_link(**SETTINGS))
        tick(app).check().run()
        self.assertIsNone(param(app))  # a changed choice takes the old address away
        button(app, url_settings.MAKE_LABEL).click().run()
        self.assertIn("t", payload(param(app)))
        tick(app).uncheck().run()
        self.assertIsNone(param(app))

    def test_without_numbers_the_users_own_stay(self) -> None:
        mine = {"w_L_include": [7], "w_L_tails": [4], "w_P_exclude2": [8]}
        app = app_with({"cfg": made_link(**CHOSEN)}, **mine)
        state = app.session_state
        for key, want in (SETTINGS | mine).items():
            if not key.startswith("w_L_S06"):
                self.assertEqual(state[key], want, key)
        for key in ("w_P_include", "w_P_exclude", "w_P_tails", "w_L_exclude"):
            self.assertEqual(state[key] if key in state else [], [], key)
        self.assertEqual(opened_info(app), [
            url_settings.OPENED + url_settings.KEPT_NUMBERS + url_settings.DROPPED])
        self.assertIsNotNone(param(app))

    def test_the_settings_page_says_what_the_address_holds(self) -> None:
        for numbers in (True, False):
            with self.subTest(numbers=numbers):
                app = settings_page(app_with({"cfg": made_link(numbers, **CHOSEN)}))
                self.assertFalse(tick(app).value)  # a new session's choice
                shown = [w.value for w in app.warning] + [c.value for c in app.caption]
                self.assertEqual(url_settings.HOLDS_NUMBERS in shown, numbers)
                self.assertEqual(url_settings.WITHOUT_NUMBERS in shown, not numbers)

    def test_remove_takes_only_this_parameter(self) -> None:
        app = app_with({"probe": "other"})
        settings_page(app)
        button(app, url_settings.MAKE_LABEL).click().run()
        self.assertIsNotNone(param(app))
        button(app, url_settings.REMOVE_LABEL).click().run()
        self.assertIsNone(param(app))
        self.assertEqual(param(app, "probe"), "other")


def _pack(data: object) -> str:
    text = data if isinstance(data, str) else json.dumps(data)
    return url_settings.encode(text)


class RefusalTest(unittest.TestCase):
    value: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.value = made_link(True, **CHOSEN)

    def bad(self) -> list[str]:
        good = payload(self.value)
        profile = good["p"]["L"]
        packed = base64.urlsafe_b64decode(self.value[2:] + "=" * (-len(self.value[2:]) % 4))
        return [
            "", "1", "1.", ".", "2." + self.value[2:], "1.!!!!", "1.AAAA", "1.中文",
            "1." + "A" * url_settings.MAX_VALUE,                     # too long
            self.value[:len(self.value) // 2],                        # cut
            "1." + base64.urlsafe_b64encode(packed + b"x").decode(),  # padded
            _pack('"' + "a" * url_settings.MAX_JSON + '"'),           # small, inflates too far
            _pack("[" * 20_000), _pack("null"), _pack([]), _pack(["g", "p", "t", "s"]),
            _pack({**good, "records": []}), _pack({**good, "g": "X"}), _pack({**good, "s": 1}),
            _pack({**good, "p": {"L": profile}}), _pack({**good, "p": {"L": profile, "P": 5}}),
            _pack({**good, "p": {**good["p"], "L": {**profile, "seed": 1}}}),
            _pack({**good, "p": {**good["p"], "L": {**profile, "m": 9999}}}),
            _pack({**good, "t": {"L": [10], "P": []}}), _pack({**good, "t": ["L", "P"]}),
            _pack({key: good[key] for key in ("g", "p", "s")}),  # numbers without the mark
        ]

    def test_every_broken_value_is_refused(self) -> None:
        for value in self.bad():
            with self.subTest(value=value[:40]):
                with self.assertRaises(ProfileError):
                    url_settings.decode(value)
        self.assertEqual(set(url_settings.decode(self.value).settings), {"L", "P"})

    def test_the_page_says_so_and_keeps_its_own_settings(self) -> None:
        values = self.bad()
        for value in (values[5], values[8], values[11]):
            with self.subTest(value=value[:40]):
                app = app_with({"cfg": value, "probe": "other"})
                self.assertEqual(len([w for w in app.warning if "沒有套用" in w.value]), 1)
                self.assertIsNone(param(app))
                self.assertEqual(param(app, "probe"), "other")
                self.assertEqual((app.session_state["w_game"], app.session_state["w_m"]), ("L", 5))


def opened(message: object, early: dict) -> None:
    """A page run that opens the address, then what the browser had stored."""
    import streamlit as st

    from lotto_studio.ui import device_store, url_settings

    url_settings.begin()
    if "done" not in st.session_state:
        st.session_state["done"] = True
        for key, value in early.items():  # changed before the browser answered
            st.session_state[key] = value
        device_store.receive(message)
    device_store.begin()
    device_store.sync()


def opened_app(message: object) -> None:
    """The whole app on an address, the browser answering with its stored copy."""
    import streamlit as st

    from lotto_studio.ui import app, device_store, url_settings

    if "done" not in st.session_state:
        st.session_state["done"] = True
        url_settings.begin()
        device_store.receive(message)
    app.main()


def sent(app: AppTest) -> dict:
    element, = app.get("bidi_component")
    return json.loads(element.proto.json)


def written(app: AppTest) -> dict:
    """What this run hands to the browser to store (after it confirmed a restore, if any)."""
    if sent(app)["op"] == "confirm":
        app.session_state["persist_ack"] = True
        app.run()
    data = sent(app)
    assert data["op"] == "write", data["op"]
    return json.loads(data["value"])


def settings_of(copy: dict) -> dict:
    return {"game": copy["game"], "tails": copy["tails"], "scope": copy["scope"],
            "profiles": {code: json.loads(text) for code, text in copy["profiles"].items()}}


class StoredCopyTest(unittest.TestCase):
    rows: list

    @classmethod
    def setUpClass(cls) -> None:
        cls.rows = records.from_result({"game": "L", "m": 2, "seed": 4},
                                       generate({"game": "L", "m": 2, "seed": 4}))

    def open_both(self, link: str, early: dict | None = None, whole: bool = False,
                  **stored_state: object) -> tuple[AppTest, dict]:
        """The address, then this device's copy of the given settings and the records."""
        data = payload(made_link(True, **stored_state))
        stored = device_store.pack(
            data["g"], {code: json.dumps(p) for code, p in data["p"].items()}, data["t"],
            data["s"], records.to_json(self.rows))
        script, args = ((opened_app, ({"value": stored},)) if whole
                        else (opened, ({"value": stored}, early or {})))
        app = AppTest.from_function(script, args=args, default_timeout=180)
        app.query_params["cfg"] = link
        app.run()
        self.assertFalse(app.exception)
        state = app.session_state
        self.assertEqual(state["records"], self.rows)
        self.assertTrue(state["persist_on"])
        self.assertFalse(state["persist_skipped"])
        self.assertEqual(state["persist_problems"], [])
        return app, json.loads(stored)

    def assert_held(self, app: AppTest, stored: dict) -> None:
        copy = written(app)
        self.assertEqual(settings_of(copy), settings_of(stored))
        self.assertEqual(copy["records"], stored["records"])  # records are saved as ever
        self.assertIn(device_store.ADDRESS_NOT_SAVED, [i.value for i in app.info])

    def assert_saved(self, app: AppTest, m: int) -> None:
        copy = written(app)
        self.assertEqual(json.loads(copy["profiles"]["P"])["m"], m)
        self.assertEqual(copy["records"], records.to_json(self.rows))
        self.assertNotIn(device_store.ADDRESS_NOT_SAVED, [i.value for i in app.info])

    def test_the_address_wins_on_screen_for_what_it_carries(self) -> None:
        app, _ = self.open_both(made_link(True, **CHOSEN), w_m=7, w_L_include=[5])
        state = app.session_state
        self.assertEqual((state["w_game"], state["w_m"], state["w_mode"]), ("P", 3, "strict"))
        self.assertEqual((state["w_L_include"], state["w_P_include"]), ([], [3]))

    def test_opening_an_address_does_not_replace_the_stored_settings(self) -> None:
        for numbers in (True, False):
            with self.subTest(numbers=numbers):
                app, stored = self.open_both(made_link(numbers, **CHOSEN), w_m=7,
                                             w_L_include=[5])
                self.assert_held(app, stored)
                app.run()
                app.session_state["w_game"] = "L"  # looking at the other game changes nothing
                app.run()
                self.assert_held(app, stored)

    def test_a_changed_setting_or_the_button_saves_what_is_on_screen(self) -> None:
        link = made_link(True, **CHOSEN)
        app, stored = self.open_both(link, w_m=7)
        self.assert_held(app, stored)
        app.session_state["w_m"] = 2
        app.run()
        self.assert_saved(app, 2)
        app, stored = self.open_both(link, w_m=7)
        self.assert_held(app, stored)
        button(app, device_store.ADOPT_LABEL).click().run()
        self.assert_saved(app, 3)

    def test_tickets_the_app_takes_back_are_not_the_users_change(self) -> None:
        link = made_link(w_m=8)  # more than the other game allows
        app, stored = self.open_both(link, whole=True, w_m=2)
        self.assert_held(app, stored)
        app.radio(key="w_game").set_value("P").run()
        self.assertEqual(app.session_state["w_m"], 6)  # taken back to this game's limit
        app.run()
        app.segmented_control(key="w_page").set_value("歷史統計").run()
        self.assert_held(app, stored)
        app.segmented_control(key="w_page").set_value("策略選號").run()
        app.number_input(key="w_m").set_value(3).run()  # the user's own change
        self.assert_saved(app, 3)

    def test_a_change_made_before_the_copy_was_read_is_saved(self) -> None:
        app, _ = self.open_both(made_link(True, **CHOSEN), {"w_m": 2}, w_m=7)
        self.assert_saved(app, 2)

    def test_without_numbers_the_stored_ones_come_back(self) -> None:
        app, stored = self.open_both(made_link(**CHOSEN), w_m=7, w_L_include=[5],
                                     w_L_tails=[2], w_P_include2=[6])
        state = app.session_state
        self.assertEqual((state["w_game"], state["w_m"]), ("P", 3))
        self.assertEqual((state["w_L_include"], state["w_L_tails"], state["w_P_include2"]),
                         ([5], [2], [6]))
        self.assert_held(app, stored)
        app.run()
        self.assertIsNotNone(param(app))  # the address holds no numbers: it stays
        self.assertEqual(state["w_L_include"], [5])


if __name__ == "__main__":
    unittest.main()

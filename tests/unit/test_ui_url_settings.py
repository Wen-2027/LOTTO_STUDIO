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


def made_link(**state: object) -> str:
    """The address value the button makes, for settings already in the session."""
    app = settings_page(app_with(**state))
    button(app, url_settings.MAKE_LABEL).click().run()
    assert not app.exception, [e.value for e in app.exception]
    return param(app)


def payload(value: str) -> dict:
    body = value.partition(".")[2]
    return json.loads(zlib.decompress(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))))


class RoundTripTest(unittest.TestCase):
    value: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.value = made_link(**CHOSEN)

    def test_both_games_come_back_and_the_address_stays_until_a_change(self) -> None:
        app = app_with({"cfg": self.value, "probe": "other"})
        state = app.session_state
        for key, want in CHOSEN.items():
            if not key.startswith("w_L_S06"):  # a window of 77 is checked below
                self.assertEqual(state[key], want, key)
        self.assertEqual((state["w_L_S06_Wsel"], state["w_L_S06_Wcustom"]), (CUSTOM_WINDOW, 77))
        self.assertEqual([i.value for i in app.info if i.value == url_settings.OPENED],
                         [url_settings.OPENED])
        settings_page(app)
        self.assertEqual(param(app), self.value)  # nothing changed: a reload gives the same
        self.assertEqual(state["w_m"], 3)
        app.segmented_control(key="w_page").set_value("策略選號").run()
        app.number_input(key="w_m").set_value(2).run()
        self.assertIsNone(param(app))  # so a reload cannot bring the old settings back
        self.assertEqual(param(app, "probe"), "other")
        app.run()
        self.assertEqual(app.session_state["w_m"], 2)
        self.assertNotIn(url_settings.OPENED, [i.value for i in app.info])

    def test_only_settings_are_in_it(self) -> None:
        rows = records.from_result({"game": "L", "m": 2, "seed": 4},
                                   generate({"game": "L", "m": 2, "seed": 4}))
        value = made_link(**CHOSEN, w_seed="3141592653", records=rows)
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
        cls.value = made_link(**CHOSEN)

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


def opened(message: object) -> None:
    """A page run that opens the address, then what the browser had stored."""
    import streamlit as st

    from lotto_studio.ui import device_store, url_settings

    url_settings.begin()
    if "done" not in st.session_state:
        st.session_state["done"] = True
        device_store.receive(message)


class StoredCopyTest(unittest.TestCase):
    def test_the_address_wins_for_settings_and_the_records_come_back(self) -> None:
        rows = records.from_result({"game": "L", "m": 2, "seed": 4},
                                   generate({"game": "L", "m": 2, "seed": 4}))
        link = made_link(**CHOSEN)
        stored = device_store.pack(
            "L", {code: json.dumps(p) for code, p in payload(made_link(w_m=7))["p"].items()},
            {}, "set", records.to_json(rows))
        app = AppTest.from_function(opened, args=({"value": stored},), default_timeout=180)
        app.query_params["cfg"] = link
        app.run()
        self.assertFalse(app.exception)
        state = app.session_state
        self.assertEqual((state["w_game"], state["w_m"], state["w_mode"]), ("P", 3, "strict"))
        self.assertEqual(state["records"], rows)
        self.assertTrue(state["persist_on"])
        self.assertFalse(state["persist_skipped"])
        self.assertEqual(state["persist_problems"], [])


if __name__ == "__main__":
    unittest.main()

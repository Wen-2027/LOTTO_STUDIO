"""T-86: the opt-in copy in the browser. Records are the engine's own tickets; no draws (D-089).

device_store.js itself needs a real browser; here it is only read.
"""
from __future__ import annotations

import ast
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from streamlit.testing.v1 import AppTest  # noqa: E402

from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.ui import device_store, records, remote  # noqa: E402

APP = str(ROOT / "streamlit_app.py")


def made(game: str = "L", **extra: object) -> list[records.Record]:
    request = {"game": game, "m": 2, "seed": 4, **extra}
    response = generate(request)
    assert response.tickets
    return records.from_result(request, response)


def copy_of(rows: list[records.Record]) -> str:
    return device_store.pack("L", {}, {}, "set", records.to_json(rows))


def session(values: dict, message: object = None) -> None:
    """A page run: what the user set first, then what the browser answered."""
    import streamlit as st

    from lotto_studio.ui import device_store

    if "out" not in st.session_state:
        for key, value in values.items():
            st.session_state[key] = value
        if message is not None:
            device_store.receive(message)
    st.session_state["out"] = device_store._text()


def run(values: dict, message: object = None) -> AppTest:
    app = AppTest.from_function(session, args=(values, message), default_timeout=180).run()
    assert not app.exception, [e.value for e in app.exception]
    return app


def settling(values: dict, message: object, then: dict) -> None:
    """A restore, then a run that starts with what the browser sends back."""
    import streamlit as st

    from lotto_studio.ui import device_store

    if "restored" not in st.session_state:
        st.session_state["restored"] = True
        device_store.receive(message)
    else:
        for key, value in then.items():
            st.session_state[key] = value
        device_store.begin()
    device_store.sync()


def sent(app: AppTest) -> dict:
    """What the app hands to the component in this run."""
    element, = app.get("bidi_component")
    return json.loads(element.proto.json)


CHOSEN = {"w_game": "P", "w_m": 3, "w_mode": "strict", "w_h4": False, "w_P_S03_enabled": False,
          "w_P_include": [3], "w_P_exclude": [1], "w_P_tails": [7], "w_include_scope": "each",
          "w_L_S02_locked": True}


def toggle(app: AppTest):
    return next(t for t in app.toggle if t.label == device_store.LABEL)


class CopyTest(unittest.TestCase):
    def test_settings_and_records_come_back_in_a_new_session(self) -> None:
        rows = made("P")
        before = run({**CHOSEN, "records": rows}).session_state["out"]
        app = run({}, {"value": before})
        for key, value in CHOSEN.items():
            self.assertEqual(app.session_state[key], value, key)
        self.assertEqual(app.session_state["records"], rows)
        self.assertEqual(app.session_state["persist_problems"], [])
        self.assertTrue(app.session_state["persist_on"])
        self.assertEqual(app.session_state["out"], before)  # nothing changed: nothing rewritten

    def test_what_the_user_already_set_is_not_overwritten(self) -> None:
        stored = run(CHOSEN).session_state["out"]
        mine = made()
        app = run({"w_m": 7, "records": mine},
                  {"value": device_store.pack(**_parts(stored, records.to_json(made("P"))))})
        self.assertEqual(app.session_state["w_m"], 7)
        self.assertNotIn("w_game", app.session_state)
        self.assertTrue(app.session_state["persist_skipped"])
        self.assertFalse(app.session_state["persist_on"])  # the stored copy is left as it is
        self.assertEqual(len(app.session_state["records"]), 4)
        self.assertEqual(app.session_state["records"][-2:], mine)

    def test_old_values_of_the_browser_do_not_undo_a_restore(self) -> None:
        message = {"value": run(CHOSEN).session_state["out"]}
        for then, m, op in (({"w_m": 5, "w_mode": "auto_relax"}, 3, "confirm"),  # stale browser
                            ({"w_m": 2, "w_mode": "auto_relax"}, 2, "confirm"),  # and a tap
                            ({"w_m": 2}, 2, "confirm")):  # the user's own change stays
            with self.subTest(then=then):
                app = AppTest.from_function(settling, args=({}, message, then),
                                            default_timeout=180).run()
                self.assertEqual(sent(app)["op"], "confirm")  # nothing written yet
                app.run()
                self.assertEqual((app.session_state["w_m"], app.session_state["w_mode"],
                                  sent(app)["op"]), (m, "strict", op))

    def test_writing_starts_once_the_browser_has_drawn_the_values(self) -> None:
        message = {"value": run(CHOSEN).session_state["out"]}
        app = AppTest.from_function(settling, args=({}, message, {}), default_timeout=180).run()
        app.run()
        self.assertEqual(sent(app)["op"], "confirm")  # no answer yet
        app.session_state["persist_ack"] = True
        app.run()
        self.assertEqual(sent(app)["op"], "write")

    def test_a_game_tapped_before_the_answer_stays_and_the_rest_is_restored(self) -> None:
        stored = run({"w_m": 3}).session_state["out"]
        app = run({"w_game": "P"}, {"value": stored})
        self.assertEqual((app.session_state["w_game"], app.session_state["w_m"],
                          app.session_state["persist_on"]), ("P", 3, True))

    def test_bad_content_is_reported_and_nothing_raises(self) -> None:
        good = copy_of(made())
        for text in ("", "{", "null", "[]", "1", "[" * 100_000, "x" * (device_store.MAX_STORED + 1),
                     good.replace('"version":1', '"version":2'),
                     good.replace(device_store.FORMAT, "other"),
                     json.dumps({**json.loads(good), "records": None}),
                     json.dumps({**json.loads(good), "records": "\ud800"}),
                     json.dumps({**json.loads(good), "profiles": []}),
                     json.dumps({**json.loads(good), "profiles": {"L": 5, "P": "{}"}})):
            with self.subTest(text=text[:40]):
                self.assertTrue(device_store.unpack(text).problems)

    def test_one_bad_row_keeps_the_others_and_leaves_the_copy_alone(self) -> None:
        data = json.loads(records.to_json(made()))
        data["records"][0]["amount"] = 1
        text = device_store.pack("L", {}, {}, "set", json.dumps(data))
        app = run({}, {"value": text})
        self.assertEqual(len(app.session_state["records"]), 1)
        self.assertEqual(len(app.session_state["persist_problems"]), 1)
        self.assertFalse(app.session_state["persist_on"])  # so it is not written over

    def test_an_unreadable_or_oversized_copy_or_no_storage(self) -> None:
        for message in ({"value": 5}, {"big": True}, {"unavailable": True}, {"value": None},
                        "text", {}):
            with self.subTest(message=message):
                app = run({}, message)
                self.assertEqual(app.session_state["records"], [])  # read by the script
                self.assertFalse("persist_on" in app.session_state
                                 and app.session_state["persist_on"])


def _parts(stored: str, rows: str) -> dict:
    data = json.loads(stored)
    return {"game": data["game"], "profiles": data["profiles"], "tails": data["tails"],
            "scope": data["scope"], "records": rows}


class PageTest(unittest.TestCase):
    def test_nothing_is_written_or_cleared_before_the_copy_has_been_read(self) -> None:
        app = AppTest.from_file(APP, default_timeout=180).run()
        self.assertEqual(sent(app)["op"], "read")
        app.segmented_control(key="w_page").set_value("設定").run()
        self.assertFalse(toggle(app).value)  # opt-in
        toggle(app).set_value(True).run()
        app.run()
        self.assertEqual(sent(app)["op"], "read")

    def test_switching_off_or_clearing_deletes_the_copy(self) -> None:
        app = AppTest.from_file(APP, default_timeout=180)
        app.session_state["persist_loaded"] = True  # the browser had nothing stored
        app.run()
        self.assertEqual(sent(app)["op"], "idle")
        app.segmented_control(key="w_page").set_value("設定").run()
        toggle(app).set_value(True).run()
        self.assertEqual(sent(app)["op"], "write")
        toggle(app).set_value(False).run()
        self.assertEqual(sent(app)["op"], "clear")
        app.run()
        self.assertEqual(sent(app)["op"], "clear")  # a lost run does not lose the request
        toggle(app).set_value(True).run()
        next(b for b in app.button if b.label == device_store.CLEAR_LABEL).click().run()
        self.assertEqual((sent(app)["op"], toggle(app).value), ("clear", False))


class SourceTest(unittest.TestCase):
    """STATIC checks of code structure; no previous draw or purchase is built (D-089).

    Unverified at run time: a source's previous draw being left out, purchase marks coming
    back, and a log-out deleting the copy.
    """

    @staticmethod
    def function(module: object, name: str) -> ast.FunctionDef:
        tree = ast.parse(Path(module.__file__).read_text("utf-8"))
        return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)

    def test_only_a_typed_previous_draw_is_stored(self) -> None:
        body = self.function(device_store, "stored_record").body[1:]
        self.assertEqual([ast.unparse(s) for s in body],
                         ["if record.get('previous_source') == 'user':\n    return record",
                          "return {**record, 'previous_draw': None}"])
        self.assertIn("[stored_record(r) for r in records_view.records()]",
                      ast.unparse(self.function(device_store, "_records")))

    def test_a_log_out_deletes_the_copy(self) -> None:
        receive = ast.unparse(self.function(remote, "receive"))
        self.assertLess(receive.index("_drop(GONE[code], code)"), receive.index("if code in LOGOUTS:"))
        self.assertIn("device_store.forget()", receive)
        script = Path(remote.__file__).with_name("remote.js").read_text("utf-8")
        for code in remote.LOGOUTS:
            self.assertIn(f'"{code}"', script)
        self.assertEqual(remote.LOGOUTS, ("logout", "kept", "unmarked"))


class ScriptTest(unittest.TestCase):
    """What can be seen in device_store.js without a browser."""

    SOURCE = Path(device_store.__file__).with_name("device_store.js").read_text("utf-8")

    def test_one_key_of_local_storage_and_nothing_else(self) -> None:
        self.assertIn('const KEY = "lotto-studio/device-save";', self.SOURCE)
        for word in ("indexedDB", "lotto-remote", "fetch(", "XMLHttpRequest", "sendBeacon",
                     "sessionStorage", "document.", "console.", "http", "import ", ".clear()"):
            self.assertNotIn(word, self.SOURCE)
        self.assertEqual(self.SOURCE.count("localStorage.getItem(KEY)"), 2)
        self.assertEqual(self.SOURCE.count("localStorage.setItem(KEY, data.value)"), 1)
        self.assertEqual(self.SOURCE.count("localStorage.removeItem(KEY)"), 1)


if __name__ == "__main__":
    unittest.main()

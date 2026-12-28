"""The temporary passkey probe: its switch and what can be read in its source.

The ceremonies need a browser and a real device; nothing here stands in for either.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.ui import app as app_module, deploy_data, local_data, passkey_probe  # noqa: E402


def run(query: dict[str, str]) -> AppTest:
    app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180)
    app.query_params.update(query)
    return app.run()


class SwitchTest(unittest.TestCase):
    def test_only_the_exact_address_asks_for_the_probe(self) -> None:
        for query, wanted in (({}, False), ({"probe": "passkey"}, True), ({"probe": ""}, False),
                              ({"probe": "Passkey"}, False), ({"passkey": "probe"}, False)):
            with mock.patch.object(passkey_probe.st, "query_params", query):
                self.assertEqual(passkey_probe.requested(), wanted, query)

    def test_the_probe_page_runs_nothing_else_of_the_app(self) -> None:
        off = AssertionError("the probe must not look at any data source")
        with mock.patch.object(deploy_data, "configured", side_effect=off), \
                mock.patch.object(local_data, "remote", side_effect=off), \
                mock.patch.object(local_data, "configured", side_effect=off):
            app = run({"probe": "passkey"})
        self.assertEqual([e.value for e in app.exception], [])
        for drawn in (app.title, app.caption, app.info, app.button, app.markdown):
            self.assertEqual(len(drawn), 0)
        self.assertEqual(len(app.get("html")), 0)
        self.assertNotIn("w_page", app.session_state)

    def test_another_value_leaves_the_app_as_it_is(self) -> None:
        app = run({"probe": "other"})
        self.assertEqual([t.value for t in app.title], ["LOTTO STUDIO"])
        self.assertEqual([e.proto.body for e in app.get("html")], [app_module.TOUCH_STYLE])


class SourceTest(unittest.TestCase):
    """Static reads only."""

    SCRIPT = Path(passkey_probe.__file__).with_name("passkey_probe.js").read_text("utf-8")
    MODULE = Path(passkey_probe.__file__).read_text("utf-8")

    def test_nothing_goes_back_to_the_server_or_anywhere_else(self) -> None:
        for word in ("setStateValue", "setTriggerValue", "fetch(", "XMLHttpRequest", "sendBeacon",
                     "WebSocket", "EventSource", "import(", "import ", "http:", "https:",
                     "localStorage", "sessionStorage", "indexedDB", "document.cookie", "console.",
                     "innerHTML", "postMessage", "clipboard"):
            self.assertNotIn(word, self.SCRIPT)
        for word in ("_change", "data=", "secrets", "session_state", "environ"):
            self.assertNotIn(word, self.MODULE)

    def test_every_ceremony_requires_user_verification_and_there_is_no_input(self) -> None:
        self.assertEqual(re.findall(r'userVerification: "(\w+)"', self.SCRIPT), ["required"] * 2)
        self.assertEqual(self.SCRIPT.count("navigator.credentials.create("), 1)
        self.assertEqual(self.SCRIPT.count("navigator.credentials.get("), 1)
        self.assertNotIn("<input", passkey_probe._HTML)

    def test_the_second_device_compares_without_creating(self) -> None:
        body = self.SCRIPT[self.SCRIPT.index("async function compare()"):
                           self.SCRIPT.index("async function clean()")]
        self.assertIn("ask([], ", body)
        self.assertNotIn("create(", body)

    def test_ids_the_script_looks_for_are_in_the_page(self) -> None:
        looked = set(re.findall(r'"#([\w-]+)"', self.SCRIPT))
        self.assertLessEqual(looked, set(re.findall(r'\bid="([\w-]+)"', passkey_probe._HTML)))


if __name__ == "__main__":
    unittest.main()

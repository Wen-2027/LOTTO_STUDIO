"""Batch prize check against historical periods (T-54): the states without any draw (D-086)."""
from __future__ import annotations

import unittest

from streamlit.testing.v1 import AppTest

import test_ui_local_data as fixtures
from test_ui_stats_page import PageBase
from lotto_studio.engine import generate
from lotto_studio.ui.batch_prize import compare
from lotto_studio.ui.records import from_result
from lotto_studio.ui.texts import NOT_ENABLED


def ticket() -> dict:
    """A record of one really generated ticket."""
    request = {"game": "L", "m": 1}
    return from_result(request, generate(request))[0]


class CompareTest(unittest.TestCase):
    def test_empty_input_is_refused(self) -> None:
        for records in ([], [ticket()]):
            with self.assertRaises(ValueError):
                compare("L", records, [])


class BatchPageTest(PageBase):
    def prize(self, configured: bool = True, address: str = "localhost") -> AppTest:
        """The history prize check, switched on inside the records page."""
        app = self.open("我的購號", configured, address)
        app.toggle(key="w_show_prize").set_value(True).run()
        self.assert_clean(app)
        return app

    def batch(self, app: AppTest, records: list[dict]) -> AppTest:
        app.session_state["records"] = records
        app.radio(key="w_prize_mode").set_value("batch").run()
        self.assert_clean(app)
        return app

    def test_single_draw_entry_stays_the_default(self) -> None:
        fixtures.write(self.root, fixtures.HEADER_ONLY)
        app = self.prize()
        self.assertEqual(app.radio(key="w_prize_mode").value, "single")
        self.assertEqual(app.radio(key="w_prize_game").value, "L")

    def test_no_usable_data(self) -> None:
        for content in (fixtures.HEADER_ONLY,):
            fixtures.write(self.root, content)
            for configured, address in ((False, "localhost"), (True, "0.0.0.0"), (True, "localhost")):
                with self.subTest(content=content[:8], configured=configured, address=address):
                    app = self.batch(self.prize(configured, address), [ticket()])
                    self.assertEqual(len(app.table), 0)
                    self.assertTrue(any(i.value.startswith(NOT_ENABLED) for i in app.info))


if __name__ == "__main__":
    unittest.main()

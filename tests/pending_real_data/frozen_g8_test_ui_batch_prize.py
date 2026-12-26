"""Batch prize check against historical periods (T-54): the states without any draw (D-086)."""
from __future__ import annotations

import unittest

from streamlit.testing.v1 import AppTest

import test_ui_local_data as fixtures
from test_ui_stats_page import PageBase
from lotto_studio.ui.batch_prize import compare
from lotto_studio.ui.texts import NOT_ENABLED

MAIN = (1, 2, 3, 4, 5, 6)


def ticket(main: tuple[int, ...] = MAIN, second: int | None = None) -> dict:
    return {"game": "L" if second is None else "P", "main": list(main), "second": second,
            "seed": None, "rng_version": None, "history_hash": None, "previous_draw": None,
            "previous_source": None}


class CompareTest(unittest.TestCase):
    def test_empty_input_is_refused(self) -> None:
        for records in ([], [ticket()]):
            with self.assertRaises(ValueError):
                compare("L", records, [])


class BatchPageTest(PageBase):
    def batch(self, app: AppTest, records: list[dict]) -> AppTest:
        app.session_state["records"] = records
        app.radio(key="w_prize_mode").set_value("batch").run()
        self.assert_clean(app)
        return app

    def test_single_draw_entry_stays_the_default(self) -> None:
        fixtures.write(self.root, fixtures.HEADER_ONLY)
        app = self.open("歷史對獎")
        self.assertEqual(app.radio(key="w_prize_mode").value, "single")
        self.assertEqual(app.radio(key="w_prize_game").value, "L")

    def test_no_usable_data(self) -> None:
        for content in (b"broken", fixtures.HEADER_ONLY):
            fixtures.write(self.root, content)
            for configured, address in ((False, "localhost"), (True, "0.0.0.0"), (True, "localhost")):
                with self.subTest(content=content[:8], configured=configured, address=address):
                    app = self.batch(self.open("歷史對獎", configured, address), [ticket()])
                    self.assertEqual(len(app.table), 0)
                    self.assertTrue(any(i.value.startswith(NOT_ENABLED) for i in app.info))


if __name__ == "__main__":
    unittest.main()

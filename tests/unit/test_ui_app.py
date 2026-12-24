"""UI behaviour through streamlit.testing. The only numbers typed in are abstract."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.ui.texts import FOOTER, NO_DATA  # noqa: E402

ABSTRACT_PREVIOUS = [1, 2, 3, 4, 5, 6]  # abstract input, not a draw record


def start() -> AppTest:
    app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180)
    return app.run()


def generate(app: AppTest) -> AppTest:
    next(b for b in app.button if b.label == "產生號碼").click()
    return app.run()


def ticket_lines(app: AppTest) -> list[str]:
    return [m.value for m in app.markdown if m.value.startswith("**第 ")]


def walk(node):
    yield node
    for child in getattr(node, "children", {}).values():
        yield from walk(child)


class AppTestCase(unittest.TestCase):
    def assert_clean(self, app: AppTest) -> None:
        self.assertEqual([e.value for e in app.exception], [])

    def assert_footer(self, app: AppTest) -> None:
        self.assertEqual([c.value for c in app.caption].count(FOOTER), 1)

    def test_loads_with_defaults(self) -> None:
        app = start()
        self.assert_clean(app)
        self.assert_footer(app)
        self.assertEqual(app.radio(key="w_game").value, "L")
        self.assertEqual(app.radio(key="w_mode").value, "strict")
        self.assertEqual(app.number_input(key="w_m").value, 1)
        self.assertEqual(app.multiselect(key="w_L_previous").value, [])
        self.assertTrue(any("需要上一期號碼" in i.value for i in app.info))

    def test_default_request_without_previous_draw_shows_guidance(self) -> None:
        app = generate(start())
        self.assert_clean(app)
        self.assertEqual(ticket_lines(app), [])
        self.assertIn("DATA_UNAVAILABLE", app.error[0].value)
        self.assertTrue(any("請輸入上期第一區 6 個號碼" in m.value for m in app.markdown))

    def test_s01_disabled_produces_tickets_and_saves_records(self) -> None:
        app = start()
        app.radio(key="w_game").set_value("P").run()
        app.toggle(key="w_P_S01_enabled").set_value(False).run()
        app.number_input(key="w_m").set_value(2).run()
        app.text_input(key="w_seed").set_value("1").run()
        generate(app)
        self.assert_clean(app)
        self.assert_footer(app)
        self.assertEqual(len(ticket_lines(app)), 2)
        self.assertTrue(all("第二區" in line for line in ticket_lines(app)))
        next(b for b in app.button if b.label == "存入我的紀錄").click()
        app.run()
        self.assert_clean(app)
        self.assertEqual(len(app.session_state["records"]), 2)
        # records and settings survive a visit to another page
        app.radio(key="w_page").set_value("統計").run()
        app.radio(key="w_page").set_value("選號").run()
        self.assert_clean(app)
        self.assertEqual(app.radio(key="w_game").value, "P")
        self.assertFalse(app.toggle(key="w_P_S01_enabled").value)
        self.assertEqual(app.number_input(key="w_m").value, 2)
        self.assertEqual(len(app.session_state["records"]), 2)

    def test_manual_previous_draw_is_labelled_user_input(self) -> None:
        app = start()
        app.radio(key="w_game").set_value("P").run()
        app.multiselect(key="w_P_previous").set_value(ABSTRACT_PREVIOUS).run()
        generate(app)
        self.assert_clean(app)
        self.assertEqual(len(ticket_lines(app)), 1)
        self.assertTrue(any("上期號碼來源：使用者輸入" in c.value for c in app.caption))

    def test_over_capacity_shows_reason_and_no_numbers(self) -> None:
        app = start()
        app.toggle(key="w_L_S01_enabled").set_value(False).run()
        app.number_input(key="w_m").set_value(9).run()
        generate(app)
        self.assert_clean(app)
        self.assertEqual(ticket_lines(app), [])
        self.assertIn("INFEASIBLE", app.error[0].value)
        self.assertTrue(any("最多 8 注" in m.value for m in app.markdown))
        self.assertTrue(any("可以調整" in m.value for m in app.markdown))

    def test_relaxation_log_precedes_results(self) -> None:
        app = start()
        app.radio(key="w_game").set_value("P").run()
        app.radio(key="w_mode").set_value("auto_relax").run()
        app.number_input(key="w_m").set_value(2).run()
        for cid in ("S01", "S02", "S04", "S05"):
            app.toggle(key=f"w_P_{cid}_enabled").set_value(False).run()
        app.slider(key="w_P_S03_range").set_range(21, 21).run()
        generate(app)
        self.assert_clean(app)
        self.assertEqual(len(ticket_lines(app)), 2)
        order = list(walk(app.main))
        table = next(i for i, n in enumerate(order) if n.type in ("table", "arrow_table"))
        first = next(i for i, n in enumerate(order)
                     if n.type == "markdown" and n.value.startswith("**第 "))
        self.assertLess(table, first)

    def test_disabled_condition_shows_locked_out_controls(self) -> None:
        app = start()
        self.assertFalse(app.checkbox(key="w_L_S09_locked").value)
        self.assertTrue(app.checkbox(key="w_L_S09_locked").disabled)
        self.assertTrue(app.number_input(key="w_L_S09_M").disabled)
        self.assertFalse(app.number_input(key="w_L_S01_r").disabled)
        app.toggle(key="w_L_S09_enabled").set_value(True).run()
        self.assert_clean(app)
        self.assertFalse(app.checkbox(key="w_L_S09_locked").disabled)
        self.assertFalse(app.number_input(key="w_L_S09_M").disabled)

    def test_prize_check_uses_only_typed_numbers(self) -> None:
        app = start()
        app.radio(key="w_page").set_value("對獎").run()
        self.assert_clean(app)
        self.assert_footer(app)
        self.assertEqual(app.multiselect(key="w_prize_L_main").value, [])
        self.assertIsNone(app.selectbox(key="w_prize_L_extra").value)
        self.assertEqual(len(app.table), 0)
        # abstract tickets and an abstract "draw", not draw records
        app.session_state["records"] = [
            {"game": "L", "main": [1, 2, 3, 4, 5, 6], "second": None,
             "seed": None, "previous_source": None},
            {"game": "P", "main": [1, 2, 3, 4, 5, 6], "second": 1,
             "seed": None, "previous_source": None},
        ]
        app.multiselect(key="w_prize_L_main").set_value([1, 2, 3, 10, 11, 12]).run()
        self.assertEqual(len(app.table), 0)
        app.selectbox(key="w_prize_L_extra").set_value(4).run()
        self.assert_clean(app)
        shown = app.table[0].value.to_dict("records")
        self.assertEqual(shown, [{"注": 1, "號碼": "01 02 03 04 05 06", "第一區命中": 3,
                                  "含特別號": "是", "獎級": "獎級規則尚未驗證"}])
        # the typed numbers survive a visit to another page
        app.radio(key="w_page").set_value("統計").run()
        app.radio(key="w_page").set_value("對獎").run()
        self.assert_clean(app)
        self.assertEqual(app.selectbox(key="w_prize_L_extra").value, 4)
        self.assertEqual(len(app.table), 1)

    def test_prize_table_is_paged(self) -> None:
        app = start()
        app.radio(key="w_page").set_value("對獎").run()
        # abstract tickets and an abstract "draw", not draw records
        app.session_state["records"] = [
            {"game": "L", "main": [1, 2, 3, 4, 5, 6], "second": None,
             "seed": None, "previous_source": None}] * 1000
        app.multiselect(key="w_prize_L_main").set_value([1, 2, 3, 10, 11, 12]).run()
        app.selectbox(key="w_prize_L_extra").set_value(4).run()
        self.assert_clean(app)
        self.assertEqual(list(app.table[0].value["注"]), list(range(1, 51)))
        app.number_input(key="w_prize_page").set_value(20).run()
        self.assert_clean(app)
        self.assertEqual(list(app.table[0].value["注"]), list(range(951, 1001)))
        # fewer records than the chosen page: fall back to the last page
        app.session_state["records"] = app.session_state["records"][:60]
        app.run()
        self.assert_clean(app)
        self.assertEqual(list(app.table[0].value["注"]), list(range(51, 61)))

    def test_other_pages_have_no_figures(self) -> None:
        app = start()
        for page in ("統計", "回測", "資料健康"):
            with self.subTest(page=page):
                app.radio(key="w_page").set_value(page).run()
                self.assert_clean(app)
                self.assert_footer(app)
                self.assertEqual([i.value for i in app.info], [NO_DATA])
                self.assertEqual(ticket_lines(app), [])
                self.assertEqual(len(app.dataframe) + len(app.table), 0)


if __name__ == "__main__":
    unittest.main()

"""Statistics page with a local data directory (T-46).

Every input is the ABSTRACT TEST VALUE of test_ui_local_data: none of it is a draw
record; files exist only in temporary directories.
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

import test_ui_local_data as fixtures
from lotto_studio.stats import main_statistics
from lotto_studio.ui import local_data
from lotto_studio.ui.texts import NOT_ENABLED


class PageBase(fixtures.Base):
    def open(self, page: str, configured: bool = True, address: str = "localhost") -> AppTest:
        fixtures.set_server_address(self, address)
        patch = mock.patch.dict(os.environ, {local_data.ENV_VAR: str(self.root)}
                                if configured else {})
        patch.start()
        self.addCleanup(patch.stop)
        app = AppTest.from_file(str(fixtures.ROOT / "streamlit_app.py"),
                                default_timeout=180).run()
        app.segmented_control(key="w_page").set_value(page).run()
        self.assert_clean(app)
        return app

    def assert_clean(self, app: AppTest) -> None:
        self.assertEqual([e.value for e in app.exception], [])


class StatisticsPageTest(PageBase):
    def full(self, app: AppTest):
        return next(t.value for t in app.table if "占期數" in t.value.columns)

    def test_window_choices_and_rankings(self) -> None:
        fixtures.write(self.root, fixtures.abstract_frame(list(range(1, 121))))
        draws = local_data.load(str(self.root), "L").draws
        app = self.open("歷史統計")
        box = app.selectbox(key="w_stats_window")
        self.assertEqual((box.value, box.options),
                         (0, ["20 期", "50 期", "100 期", "500 期", "完整歷史", "自訂統計區間"]))

        def check(expected_draws: tuple) -> None:
            self.assert_clean(app)
            expected = main_statistics(expected_draws, "L")
            self.assertTrue(any(f"樣本 {len(expected_draws):,} 期" in i.value
                                and f"{expected.first_period}～{expected.last_period}" in i.value
                                for i in app.info))
            table = self.full(app)
            self.assertEqual(list(table["次數"]), list(expected.frequency.values()))
            ranks = [t.value for t in app.table if "次數（占期數）" in t.value.columns]
            counts = [[int(x.split("（")[0]) for x in t["次數（占期數）"]] for t in ranks]
            ordered = sorted(expected.frequency.values())
            self.assertEqual(counts, [ordered[:-11:-1], ordered[:10]])

        check(draws)
        for window in (20, 50, 100):
            box = app.selectbox(key="w_stats_window")
            box.set_value(window).run()
            check(draws[-window:])
        app.selectbox(key="w_stats_window").set_value(500).run()
        check(draws)  # fewer than asked for, and it says so
        self.assertTrue(any("只有 120 期，不足 500 期" in w.value for w in app.warning))
        app.selectbox(key="w_stats_window").set_value(-1).run()
        check(draws[-50:])
        app.selectbox(key="w_stats_L_from").set_value(draws[9].period).run()
        app.selectbox(key="w_stats_L_to").set_value(draws[39].period).run()
        check(draws[9:40])
        app.selectbox(key="w_stats_L_to").set_value(draws[3].period).run()
        self.assert_clean(app)
        self.assertTrue(any("起始期別晚於" in e.value for e in app.error))
        self.assertFalse(any("占期數" in t.value.columns for t in app.table))

    def test_segment_figures_with_sample_and_cutoff(self) -> None:
        # 4 and 5 are missing: only 6..605 may be counted
        fixtures.write(self.root, fixtures.abstract_frame([1, 2, 3, *range(6, 606)]))
        app = self.open("歷史統計")
        self.assertTrue(any("樣本 600 期" in i.value and "資料截止 2002-08-29" in i.value
                            and "999000006～999000605" in i.value for i in app.info))
        frequency = self.full(app)
        self.assertEqual(len(frequency), 49)
        expected = main_statistics(local_data.load(str(self.root), "L").draws, "L")
        self.assertEqual(list(frequency["次數"]), list(expected.frequency.values()))
        self.assertEqual(frequency["次數"].sum(), 600 * 6)
        sums = next(t.value for t in app.table if t.value.columns[0].startswith("各組起點"))
        self.assertEqual(sums["期數"].sum(), 600)  # grouping loses no period
        # both extra panels are fed from the same segment
        panels = [t.value for t in app.table if "冷熱" in t.value.columns]
        self.assertEqual([len(t) for t in panels], [49])  # the second game has no file
        self.assertTrue(any("樣本 50 期" in c.value for c in app.caption))
        self.assertFalse(app.number_input(key="w_x_L_hot_n").disabled)
        self.assertTrue(app.number_input(key="w_x_P_hot_n").disabled)

        app.radio(key="w_stats_game").set_value("P").run()
        self.assert_clean(app)
        self.assertTrue(any("缺少 observations/draws_P.csv" in w.value for w in app.warning))
        self.assertFalse(any("樣本 600 期" in i.value for i in app.info))

    def test_second_game_panel_and_zones(self) -> None:
        fixtures.write(self.root, fixtures.abstract_frame(list(range(1, 101)), game="P"), "P")
        app = self.open("歷史統計")
        app.radio(key="w_stats_game").set_value("P").run()
        self.assert_clean(app)
        self.assertEqual(len(self.full(app)), 38)
        zones = next(t.value for t in app.table if "號碼數" in t.value.columns)
        self.assertEqual(list(zones["區段"]), ["01～10", "11～20", "21～30", "31～38"])
        self.assertEqual(zones["號碼數"].sum(), 600)
        self.assertEqual([len(t.value) for t in app.table if "冷熱" in t.value.columns], [8])

    def test_no_figures_without_usable_data(self) -> None:
        fixtures.write(self.root, b"broken")
        for configured, address in ((False, "localhost"), (True, "localhost"), (True, "0.0.0.0")):
            with self.subTest(configured=configured, address=address):
                app = self.open("歷史統計", configured, address)
                self.assertEqual(len(app.table), 0)
                self.assertTrue(any(i.value.startswith(NOT_ENABLED) for i in app.info))


if __name__ == "__main__":
    unittest.main()

"""Back-test page (T-51).

Every input is the ABSTRACT TEST VALUE of test_ui_local_data: none of it is a draw
record; files exist only in temporary directories.
"""
from __future__ import annotations

import unittest
from unittest import mock

from streamlit.testing.v1 import AppTest

import test_ui_local_data as fixtures
from test_ui_stats_page import PageBase
from lotto_studio.backtest import EngineStrategy, walk_forward
from lotto_studio.domain.models import Ticket
from lotto_studio.ui import backtest_view, local_data
from lotto_studio.ui.texts import NOT_ENABLED


class BacktestPageTest(PageBase):
    def data(self, count: int = 120) -> None:
        fixtures.write(self.root, fixtures.abstract_frame(list(range(1, count + 1))))

    def press(self, app: AppTest, label: str = "執行回測") -> None:
        next(b for b in app.button if b.label == label).click()
        app.run()
        self.assert_clean(app)

    def outcome(self, app: AppTest) -> dict:
        return app.session_state["backtest_result"][1]

    def test_random_control_runs_only_on_the_button_and_is_capped(self) -> None:
        self.data()
        with mock.patch.object(backtest_view, "walk_forward", wraps=walk_forward) as walk:
            app = self.open("策略回測")
            app.radio(key="w_bt_strategy").set_value("random").run()
            self.assertEqual((walk.call_count, len(app.table)), (0, 0))
            field = app.number_input(key="w_bt_periods_random")
            self.assertEqual((field.value, field.max), (100, 120))
            self.press(app)
            self.assertEqual(walk.call_count, 100)
        report = self.outcome(app)["report"]
        self.assertEqual((report["judged_from"], report["judged_to"], report["warmup_periods"]),
                         ("999000021", "999000120", 20))
        self.assertEqual(report["tickets"], 500)
        self.assertEqual(report["history_hash"], local_data.load(str(self.root), "L").history_hash)
        tables = [t.value for t in app.table]
        self.assertTrue(any("隨機期望" in t.columns and "p 值" in t.columns for t in tables))
        hits = next(t for t in tables if "命中數" in t.columns)
        self.assertEqual(sum(int(x.replace(",", "")) for x in hits["實際"]), 500)
        self.assertTrue(any(report["history_hash"] in t.get("值", []).to_list()
                            for t in tables if "值" in t.columns))
        # an earlier window can be chosen, and the old result is marked as such
        app.selectbox(key="w_bt_L_end").set_value("999000030").run()
        self.assert_clean(app)
        self.assertTrue(any("設定已變更" in i.value for i in app.info))
        self.assertEqual(app.number_input(key="w_bt_periods_random").value, 30)
        self.press(app)
        second = self.outcome(app)
        self.assertEqual((second["report"]["judged_to"], second["configurations"]),
                         ("999000030", 2))
        # another game shows nothing of it
        app.radio(key="w_bt_game").set_value("P").run()
        self.assert_clean(app)
        self.assertEqual(len(app.table), 0)

    def test_engine_matches_a_plain_walk_and_saved_settings_are_used(self) -> None:
        self.data()
        app = self.open("策略回測")
        field = app.number_input(key="w_bt_periods_engine")
        self.assertEqual((field.value, field.max), (10, 30))
        app.number_input(key="w_bt_periods_engine").set_value(2).run()
        app.number_input(key="w_bt_L_m").set_value(2).run()
        self.press(app)
        outcome = self.outcome(app)
        settings = outcome["report"]["settings"]
        self.assertEqual((settings["m"], settings["seed"]), (2, 1))
        plain = walk_forward("L", local_data.load(str(self.root), "L").draws,
                             EngineStrategy(settings), warmup=118)
        self.assertEqual(outcome["report"]["hit_counts"], plain.hit_counts())
        self.assertEqual(outcome["statuses"], {"FEASIBLE": 2})

        app.segmented_control(key="w_page").set_value("策略選號").run()
        app.number_input(key="w_m").set_value(1).run()
        app.toggle(key="w_L_S09_enabled").set_value(False).run()
        self.press(app, "產生號碼")
        app.segmented_control(key="w_page").set_value("策略回測").run()
        app.radio(key="w_bt_source").set_value("selection").run()
        self.assert_clean(app)
        self.press(app)
        settings = self.outcome(app)["report"]["settings"]
        self.assertEqual((settings["m"], settings["conditions"]["S09"]),
                         (1, {"enabled": False}))
        self.assertFalse({"history", "previous_draw"} & set(settings))
        conditions = next(t.value for t in app.table if "條件" in t.value.columns)
        self.assertEqual(len(conditions), 14)

    def test_verified_tier_table_rows_and_rejected_settings(self) -> None:
        # abstract numbers under period ids that fall inside a verified tier table
        fixtures.write(self.root, fixtures.abstract_frame(list(range(1, 41)), year=112))
        app = self.open("策略回測")
        app.radio(key="w_bt_strategy").set_value("random").run()
        app.number_input(key="w_bt_L_m").set_value(1).run()
        self.press(app)
        checks = next(t.value for t in app.table if "p 值" in t.value.columns)
        tiers = checks[checks["項目"].str.contains("規則表起始期別 103000081")]
        self.assertEqual(len(tiers), 8)
        self.assertEqual(set(tiers["方法"]), {"二項精確檢定"})
        self.assertTrue(any("規則版本日期 2014-07-22" in c.value and "最後核對日 2026-12-24" in c.value
                            for c in app.caption))

        app.radio(key="w_bt_strategy").set_value("engine").run()
        app.radio(key="w_bt_source").set_value("selection").run()
        app.session_state["last_result"] = (
            {"game": "L", "m": 1, "mode": "auto_relax", "conditions": {"S99": {}}}, None)
        app.run()
        self.press(app)
        self.assertTrue(any("回測無法執行" in e.value for e in app.error))
        self.assertNotIn("backtest_result", app.session_state)

    def test_time_budget_keeps_the_finished_periods(self) -> None:
        self.data()
        with mock.patch.object(backtest_view, "TIME_BUDGET_S", -1):
            app = self.open("策略回測")
            app.radio(key="w_bt_strategy").set_value("random").run()
            self.press(app)
        outcome = self.outcome(app)
        self.assertEqual((outcome["requested"], outcome["judged"]), (100, 1))
        self.assertTrue(any("只完成" in w.value for w in app.warning))

    def test_peeking_strategy_is_flagged_with_many_compared_settings(self) -> None:
        # period ids inside a verified tier table, so the tier checks are counted too
        fixtures.write(self.root, fixtures.abstract_frame(list(range(1, 21)), year=112))
        segment = local_data.load(str(self.root), "L").draws
        answers = {d.period: d for d in segment}

        def peek(past: tuple, period: str) -> list:  # reads the answer on purpose
            drawn = list(answers[period].main)
            rest = [n for n in range(1, 50) if n not in drawn]
            groups = [drawn] + [rest[i:i + 6] for i in range(0, 24, 6)]
            return [Ticket(tuple(sorted(g)), None) for g in groups]

        result = walk_forward("L", segment, peek, warmup=5, stop=20)
        for configurations in (1, 5, 40):
            with self.subTest(configurations=configurations):
                data = backtest_view.assess(result, {"game": "L", "m": 5}, configurations,
                                            seed=1, h4=True, h6=True)
                level = data["alpha"] / data["tests_counted"]
                check = data["checks"][0]
                self.assertTrue(check["significant"], check)
                self.assertTrue(backtest_view.decidable(check, data["simulation"]["runs"], level))

    def test_too_few_runs_is_not_reported_as_within_chance(self) -> None:
        check = {"method": "simulation"}
        self.assertFalse(backtest_view.decidable(check, 1_000, 0.05 / 26))
        self.assertTrue(backtest_view.decidable({"method": "binomial"}, 1_000, 1e-9))
        self.assertEqual(backtest_view.simulation_runs(1), backtest_view.MIN_RUNS)
        self.assertEqual(backtest_view.simulation_runs(10**9), backtest_view.MAX_RUNS)

    def test_nothing_without_usable_data(self) -> None:
        fixtures.write(self.root, b"broken")
        for configured, address in ((False, "localhost"), (True, "localhost"), (True, "0.0.0.0")):
            with self.subTest(configured=configured, address=address):
                app = self.open("策略回測", configured, address)
                self.assertEqual((len(app.table), len(app.button)), (0, 0))
                self.assertTrue(any(i.value.startswith(NOT_ENABLED) for i in app.info))


if __name__ == "__main__":
    unittest.main()

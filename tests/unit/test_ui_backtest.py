"""Back-test page (T-51): the states without any draw (D-086). Runs need draws and are not tested.

Files exist only in temporary directories.
"""
from __future__ import annotations

import ast
import inspect
import unittest
from collections import Counter
from unittest import mock

import numpy as np

import test_ui_local_data as fixtures
from test_ui_stats_page import PageBase
from lotto_studio.backtest import Distribution, period_pmf
from lotto_studio.domain.conditions import DEFAULT_RELAX_ORDER
from lotto_studio.ui import backtest_view, research_view
from lotto_studio.ui.texts import NOT_ENABLED


class BacktestPageTest(PageBase):
    def test_too_few_runs_is_not_reported_as_within_chance(self) -> None:
        """Exact law, no runs: no resolution floor hides a result behind "within chance".

        Rules and counts only, no back-test and no observation: the law of 500 periods of
        five tickets, asked at the end of its own support.
        """
        hits = np.repeat(np.arange(7)[:, None], 2, axis=1)
        law = Distribution.of(Counter({tuple(period_pmf("L", 5, hits).tolist()): 500}), 0.0)
        self.assertTrue(0 < law.p_value(law.offset) < backtest_view.ALPHA / 10**9)

    def test_chart_downloads_say_requested_and_judged_periods(self) -> None:
        """Static (T-136): a run stopped for time judges fewer periods than asked; the
        chart's picture and data downloads must say both. No run without draws."""
        source = inspect.getsource(backtest_view._show)
        self.assertIn('counts={"要求期數": outcome["requested"], "判定期數": outcome["judged"]}',
                      source)
        chart = inspect.getsource(backtest_view.charts.paired_bars)
        self.assertIn("y: value, **counts}", chart)
        self.assertIn('"title": {"text":', chart)

    def test_the_settings_compared_are_all_distinct_runs_of_the_session(self) -> None:
        """Static (T-213): the number for the Bonferroni level is the size of what the
        session has collected, not of this call. Calling it needs judged periods."""
        body = ast.parse(inspect.getsource(backtest_view.count_runs)).body[0].body[1:]
        wanted = (
            'runs = st.session_state.setdefault("backtest_runs", set())',
            "runs.update(json.dumps([name, settings, result.periods[0].period,\n"
            "                        result.periods[-1].period], sort_keys=True)\n"
            "            for name, settings, result in entries)",
            "return len(runs)")
        self.assertEqual([ast.unparse(s) for s in body],
                         [ast.unparse(ast.parse(line)) for line in wanted])

    def test_a_kept_result_is_judged_against_all_compared_by_now(self) -> None:
        """T-83: 0.05 over 5 checks is 0.01; with two more settings tried it is 0.05/15."""
        self.assertEqual([backtest_view.verdict(0.004, 5, k) for k in (1, 2, 3)],
                         ["是", "是", "否"])
        self.assertEqual(backtest_view.verdict(0.01, 5, 1), "否")  # strictly below, as compare
        shown = inspect.getsource(backtest_view._show)  # static: showing needs judged periods
        self.assertIn('max(compared(), outcome["configurations"])', shown)
        self.assertIn('verdict(c["p_value"], len(checks), configurations)', shown)
        for stored in ("significant", "tests_counted"):  # what the first showing was held to
            self.assertNotIn(stored, shown)

    def test_mode_relax_order_and_switches_are_said(self) -> None:
        """Settings dicts only (T-220): what a run goes by, absent keys as the engine reads them."""
        rows = backtest_view._rule_rows
        default = "、".join(DEFAULT_RELAX_ORDER)
        self.assertEqual(rows("engine", {"game": "L", "mode": "auto_relax", "h4_disjoint": True}),
                         [("模式", "自動放寬"), ("放寬順序", f"原順序：{default}"),
                          ("H4 跨組零重疊", "開")])
        order = list(DEFAULT_RELAX_ORDER[::-1])
        chosen = {"game": "P", "mode": "auto_relax", "relax_order": order,
                  "h4_disjoint": False, "h6_second_disjoint": False}
        self.assertEqual(rows("engine", chosen),
                         [("模式", "自動放寬"), ("放寬順序", "自訂：" + "、".join(order)),
                          ("H4 跨組零重疊", "關"), ("H6 第二區跨組不重複", "關")])
        self.assertEqual(rows("engine", {**chosen, "mode": "strict"})[:2],
                         [("模式", "嚴格"), ("放寬順序", "不適用（嚴格模式不放寬）")])
        self.assertEqual(rows("random", {"game": "P", "mode": "auto_relax"}),
                         [("H4 跨組零重疊", "開"), ("H6 第二區跨組不重複", "開")])

    def test_both_settings_tables_list_them(self) -> None:
        """Static (T-220): showing either table needs judged periods or a started run."""
        for shown, call in ((backtest_view._show, "*_rule_rows(name, settings),"),
                            (backtest_view._fixed_rows,
                             "rows += _rule_rows(current.strategy, settings)")):
            self.assertIn(call, inspect.getsource(shown))

    def test_the_note_names_every_hand_entry_left_out(self) -> None:
        """A settings dict only (T-220): the selection page's manual entries are not applied."""
        saved = {"game": "P", "m": 2, "mode": "auto_relax", "h4_disjoint": True}
        with mock.patch.object(backtest_view, "st") as page, \
                mock.patch.object(backtest_view, "_saved_settings", return_value=saved), \
                mock.patch.object(backtest_view, "capped_input", return_value=1), \
                mock.patch.object(backtest_view, "init"):
            page.radio.return_value = "selection"
            backtest_view._settings("P", "engine")
        said = page.caption.call_args.args[0]
        for name in ("上期號碼", "必選號", "排除號", "排除尾數", "第二區指定", "不套用"):
            self.assertIn(name, said)

    def test_nothing_without_usable_data(self) -> None:
        fixtures.write(self.root, fixtures.HEADER_ONLY)
        for configured, address in ((False, "localhost"), (True, "localhost"), (True, "0.0.0.0")):
            with self.subTest(configured=configured, address=address):
                app = self.open("策略回測", configured, address)
                self.assertEqual((len(app.table), len(app.button)), (0, 0))
                self.assertTrue(any(i.value.startswith(NOT_ENABLED) for i in app.info))

    def test_both_pages_stop_through_the_shared_check(self) -> None:
        """Static (T-262): the research page needs draws to get past its own stop."""
        for page in (backtest_view, research_view):
            source = inspect.getsource(page.render)
            self.assertIn("if data is None or no_figures(data):\n        return\n", source)
            self.assertNotIn("data.problem", source)


if __name__ == "__main__":
    unittest.main()

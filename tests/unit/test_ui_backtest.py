"""Back-test page (T-51): the states without any draw (D-086). Runs need draws and are not tested.

Files exist only in temporary directories.
"""
from __future__ import annotations

import ast
import inspect
import unittest
from collections import Counter

import numpy as np

import test_ui_local_data as fixtures
from test_ui_stats_page import PageBase
from lotto_studio.backtest import Distribution, period_pmf
from lotto_studio.ui import backtest_view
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

    def test_nothing_without_usable_data(self) -> None:
        fixtures.write(self.root, fixtures.HEADER_ONLY)
        for configured, address in ((False, "localhost"), (True, "localhost"), (True, "0.0.0.0")):
            with self.subTest(configured=configured, address=address):
                app = self.open("策略回測", configured, address)
                self.assertEqual((len(app.table), len(app.button)), (0, 0))
                self.assertTrue(any(i.value.startswith(NOT_ENABLED) for i in app.info))


if __name__ == "__main__":
    unittest.main()

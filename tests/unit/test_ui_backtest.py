"""Back-test page (T-51): the states without any draw (D-086). Runs need draws and are not tested.

Files exist only in temporary directories.
"""
from __future__ import annotations

import unittest

import test_ui_local_data as fixtures
from test_ui_stats_page import PageBase
from lotto_studio.ui import backtest_view
from lotto_studio.ui.texts import NOT_ENABLED


class BacktestPageTest(PageBase):
    def test_too_few_runs_is_not_reported_as_within_chance(self) -> None:
        check = {"method": "simulation"}
        self.assertFalse(backtest_view.decidable(check, 1_000, 0.05 / 26))
        self.assertTrue(backtest_view.decidable({"method": "binomial"}, 1_000, 1e-9))
        self.assertEqual(backtest_view.simulation_runs(1), backtest_view.MIN_RUNS)
        self.assertEqual(backtest_view.simulation_runs(10**9), backtest_view.MAX_RUNS)

    def test_nothing_without_usable_data(self) -> None:
        for content in (b"broken", fixtures.HEADER_ONLY):
            fixtures.write(self.root, content)
            for configured, address in ((False, "localhost"), (True, "localhost"), (True, "0.0.0.0")):
                with self.subTest(content=content[:8], configured=configured, address=address):
                    app = self.open("策略回測", configured, address)
                    self.assertEqual((len(app.table), len(app.button)), (0, 0))
                    self.assertTrue(any(i.value.startswith(NOT_ENABLED) for i in app.info))


if __name__ == "__main__":
    unittest.main()

"""Back-test page (T-51): the states without any draw (D-086). Runs need draws and are not tested.

Files exist only in temporary directories.
"""
from __future__ import annotations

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

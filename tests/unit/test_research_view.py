"""T-83 research page without data: hidden by default, no figures. No draw is made up."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.backtest import exclusion  # noqa: E402
from lotto_studio.ui import research_view  # noqa: E402


def start() -> AppTest:
    return AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()


class ResearchPageTests(unittest.TestCase):
    def test_hidden_unless_switched_on(self) -> None:
        for value, offered in (("", False), ("0", False), ("1", True)):
            with mock.patch.dict(os.environ, {research_view.FLAG: value}):
                app = start()
                options = app.segmented_control(key="w_page").options
                self.assertEqual(research_view.PAGE in options, offered, value)

    def test_without_data_no_figures(self) -> None:
        with mock.patch.dict(os.environ, {research_view.FLAG: "1"}):
            app = start().segmented_control(key="w_page").set_value(research_view.PAGE).run()
        self.assertEqual([e.value for e in app.exception], [])
        self.assertEqual((len(app.dataframe), len(app.button)), (0, 0))
        self.assertEqual(len([i for i in app.info if i.value.startswith("尚未啟用")]), 1)

    def test_an_empty_history_rates_nothing(self) -> None:
        for game in ("L", "P"):
            table, state = research_view.rows(game, ())
            self.assertEqual(state.draws, ())
            self.assertEqual(len(table), len(exclusion.registered(game)))
            self.assertEqual({(r["觸發期數"], r["評級"], r["誤排率"], r["隨機一注中3以上"])
                              for r in table}, {(0, exclusion.TOO_FEW, "—", "—")})

    def test_the_two_rules_that_leave_out_half_say_so(self) -> None:
        for game in ("L", "P"):
            marked = [r for r in exclusion.registered(game)
                      if "約一半" in research_view.describe(r)]
            self.assertEqual([(r.code, r.args) for r in marked], [("X04", (3,)), ("X07", (5,))])

    def test_an_effect_is_named_only_where_chance_was_not_beaten(self) -> None:
        for rating in (exclusion.TOO_FEW, exclusion.SUPPORTED, exclusion.RETIRED):
            self.assertEqual(research_view.effect("L", rating, np.full(10, 5)), "—")
        few = research_view.effect("L", exclusion.NOT_BEYOND_CHANCE, np.full(100, 5))
        many = research_view.effect("L", exclusion.NOT_BEYOND_CHANCE, np.full(2000, 5))
        self.assertEqual((few, many), ("連 0.5 都測不出", "約可測出 0.8 以下"))

    def test_every_rule_has_its_own_wording(self) -> None:
        for game in ("L", "P"):
            names = [research_view.describe(r) for r in exclusion.registered(game)]
            self.assertEqual(len(set(names)), len(names))


if __name__ == "__main__":
    unittest.main()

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

from lotto_studio.backtest import condition_ratio, exclusion  # noqa: E402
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

    def test_an_empty_history_rates_no_condition(self) -> None:
        for game in ("L", "P"):
            table, (seen, totals) = research_view.condition_rows(game, ())
            self.assertEqual(len(table), 13)
            self.assertEqual({row["可判期數"] for row in table}, {0})
            self.assertEqual({row["評級"] for row in table}, {exclusion.TOO_FEW})
            self.assertEqual((seen, set(totals)), ((), set(research_view.RATED)))
            self.assertNotIn("S13", research_view.RATED)

    def test_totals_already_kept_are_carried_on(self) -> None:
        """Pass/fail outcomes only, no draw: three periods kept, none new."""
        share = condition_ratio.fixed_shares("L", condition_ratio.request_for("L"))["S02"]
        kept = condition_ratio.Running("S02").add(
            "L", condition_ratio.Series(np.ones(3, dtype=int), np.full(3, share))).kept()
        table, (_, totals) = research_view.condition_rows("L", (), ((), {"S02": kept}))
        self.assertEqual(totals["S02"], kept)
        self.assertEqual([row["可判期數"] for row in table[:2]], [0, 3])

    def test_the_condition_button_shows_a_table_and_says_how_long(self) -> None:
        def page() -> None:
            from lotto_studio.ui import research_view
            research_view._conditions("L", ())

        app = AppTest.from_function(page, default_timeout=60).run()
        self.assertFalse(app.dataframe)
        app.button(key="w_research_conditions").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.dataframe[0].value), 13)
        self.assertIn("本次計算 0 期", app.caption[-1].value)

    def test_only_a_rule_with_evidence_is_recommended(self) -> None:
        """Ratings come from outcome counts alone (5 left out per period, none or all hit)."""
        k = np.full(2000, 5)
        never, always = (exclusion.assess("L", h, k).rating for h in (k * 0, k))
        self.assertEqual((never, always), (exclusion.SUPPORTED, exclusion.RETIRED))
        said = research_view.recommendation([("甲", never), ("乙", always)])
        self.assertIn("甲", said)
        self.assertNotIn("乙", said)
        table, _ = research_view.rows("L", ())
        empty = research_view.recommendation([(r["排除規則"], r["評級"]) for r in table])
        self.assertIn("不啟用", empty)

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

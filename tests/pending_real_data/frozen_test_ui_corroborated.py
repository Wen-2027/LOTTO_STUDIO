"""Labels for year boundaries joined without official verification (D-052).

Every input is the ABSTRACT TEST VALUE of test_ui_local_data: none of it is a draw
record; files exist only in temporary directories. The health report is altered here
to the shape D-052 gives it, so these tests do not depend on how a boundary is judged.
"""
from __future__ import annotations

import unittest
from datetime import timedelta
from typing import Any
from unittest import mock

import pandas as pd

import test_ui_local_data as fixtures
from test_ui_stats_page import PageBase
from lotto_studio.data import quality
from lotto_studio.ui import local_data
from lotto_studio.ui.texts import CORROBORATED

ASSESS = quality.assess
BOUNDARY = "民國 998 年底與次年之間"


def joined(observations: pd.DataFrame, *args: Any, **kwargs: Any) -> tuple[Any, dict[str, Any]]:
    """The real report with the two years joined into one corroborated segment."""
    resolved, report = ASSESS(observations, *args, **kwargs)
    clean = resolved.clean
    report["segments"] = [{
        "first_period": clean["period"].iloc[0], "last_period": clean["period"].iloc[-1],
        "first_date": clean["draw_date"].iloc[0], "last_date": clean["draw_date"].iloc[-1],
        "rows": len(clean)}]
    report["unverified_boundaries"] = report["corroborated_boundaries"] = [998]
    report["status"] = ["STALE", "GAP_UNVERIFIED"]
    return resolved, report


def two_years() -> pd.DataFrame:
    later = fixtures.START + timedelta(days=60)
    return pd.concat([fixtures.abstract_frame(list(range(1, 61)), year=998),
                      fixtures.abstract_frame(list(range(1, 61)), year=999, start=later)])


class CorroboratedTest(PageBase):
    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.object(quality, "assess", joined)
        patch.start()
        self.addCleanup(patch.stop)
        fixtures.write(self.root, two_years())

    def labels(self, app: Any) -> list[str]:
        return [w.value for w in app.warning if CORROBORATED in w.value]

    def assert_labelled(self, app: Any, count: int = 1) -> None:
        found = self.labels(app)
        self.assertEqual(len(found), count)
        for text in found:
            self.assertIn(BOUNDARY, text)
            self.assertIn("GAP_UNVERIFIED", text)
        everything = [x.value for x in [*app.info, *app.caption, *app.markdown]]
        self.assertFalse(any("已驗證連續區段" in x or "已驗證的連續區段" in x for x in everything))

    def test_loader_keeps_only_boundaries_inside_the_segment(self) -> None:
        data = local_data.load(str(self.root), "L")
        self.assertEqual((len(data.history), data.corroborated_boundaries), (120, (998,)))
        self.assertEqual(local_data.load_health(str(self.root), "L").corroborated_boundaries,
                         (998,))

        def outside(observations: pd.DataFrame) -> tuple[Any, dict[str, Any]]:
            resolved, report = ASSESS(observations)
            report["corroborated_boundaries"] = [997]  # not crossed by the last segment
            return resolved, report

        with mock.patch.object(quality, "assess", outside):
            self.assertEqual(local_data.load(str(self.root), "L").corroborated_boundaries, ())

    def test_pages_that_use_the_history_say_so(self) -> None:
        app = self.open("策略選號")
        self.assert_labelled(app)
        # main statistics and the special-number panel
        app.segmented_control(key="w_page").set_value("歷史統計").run()
        self.assert_clean(app)
        self.assert_labelled(app, 2)
        app.segmented_control(key="w_page").set_value("策略回測").run()
        self.assert_clean(app)
        self.assert_labelled(app)
        app.segmented_control(key="w_page").set_value("歷史對獎").run()
        app.radio(key="w_prize_mode").set_value("batch").run()
        self.assert_clean(app)
        self.assert_labelled(app)

    def test_health_page_separates_corroborated_years(self) -> None:
        app = self.open("資料健康")
        self.assert_labelled(app)
        text = [m.value for m in app.markdown]
        self.assertIn("**未確認且未接合的跨年邊界：0 筆**", text)
        self.assertIn(f"**已接合的跨年邊界，{CORROBORATED}：1 筆**", text)
        self.assertTrue(any("GAP_UNVERIFIED" in x for x in text))


if __name__ == "__main__":
    unittest.main()

"""T-83: strategy comparison on the research page. Parameters and an empty history only."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.backtest import Backtest  # noqa: E402
from lotto_studio.domain.models import history_hash, parse_request  # noqa: E402
from lotto_studio.ui import compare_view  # noqa: E402


class CompareViewTests(unittest.TestCase):
    def test_each_preset_is_a_valid_request_with_its_own_conditions(self) -> None:
        for game in ("L", "P"):
            on = {}
            for preset in compare_view.PRESETS:
                settings = compare_view.preset_settings(game, preset, 5, 1)
                request = parse_request(settings)
                on[preset] = {cid for cid, c in request.conditions.items() if c.enabled}
            self.assertEqual(on["random"], set())
            self.assertEqual(on["shape"], {"S02", "S03", "S04", "S05"})
            self.assertGreater(len(on["default"]), len(on["shape"]))

    def test_no_period_gives_no_result(self) -> None:
        self.assertEqual(compare_view.walk_together("L", (), {}, 0, 0, 1.0), {})

    def test_a_preset_without_tickets_keeps_its_row(self) -> None:
        """A walk that has judged no period: nothing to compare, nothing made up."""
        walk = Backtest("L", history_hash(()), ("", ""), 0)
        [row] = compare_view.rows({"shape": walk}, {"shape": {}}, compare_view.PERIODS)
        self.assertEqual((row["判定期數"], row["注期數"], row["p 值"]), (0, 0, "—"))
        self.assertEqual(row["要求期數"], compare_view.PERIODS)  # in the downloaded table
        self.assertEqual(compare_view.judged_now([row], 3), [row])  # nothing to judge
        waiting = {**row, compare_view.VERDICT: (0.004, 5)}  # kept while more is compared
        for configurations, word in ((1, "是"), (3, "否")):
            [now] = compare_view.judged_now([waiting], configurations)
            self.assertEqual(now, {**row, compare_view.VERDICT: word})
        self.assertIsNone(compare_view.span({"shape": walk}))

    def test_without_history_nothing_can_be_run(self) -> None:
        def page() -> None:
            from lotto_studio.ui import compare_view
            compare_view.render("L", ())

        app = AppTest.from_function(page, default_timeout=60).run()
        self.assertFalse(app.exception)
        self.assertFalse(app.button)


if __name__ == "__main__":
    unittest.main()

"""Special / second-zone panels without data. The figures need draws and are not tested (D-086)."""
from __future__ import annotations

import ast
import inspect
import sys
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.ui import main_stats_view, stats_view  # noqa: E402


def source(function: object) -> str:
    return ast.unparse(ast.parse(inspect.getsource(function)))  # type: ignore[arg-type]


def open_page() -> AppTest:
    app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()
    return app.segmented_control(key="w_page").set_value("歷史統計").run()


class ExtraPanelTest(unittest.TestCase):
    def test_without_data_no_figures(self) -> None:
        app = open_page()
        self.assertEqual([e.value for e in app.exception], [])
        self.assertEqual(len(app.table), 0)
        self.assertEqual(len([i for i in app.info if i.value.startswith("尚未啟用")]), 3)

    def test_each_panel_says_what_the_main_figures_say(self) -> None:
        """T-177, static only: the warnings depend on real draws."""
        self.assertIn("data_warnings(data, game, stats.last_date)", source(stats_view._panel))
        self.assertIn("data_warnings(data, game, stats.last_date)", source(main_stats_view._show))
        said = source(main_stats_view.data_warnings)
        for part in ("if data.newer_unverified:", "if data.stale:",
                     "_not_counted(data, game, last_date)", "for note in data.notes:"):
            self.assertIn(part, said)

if __name__ == "__main__":
    unittest.main()

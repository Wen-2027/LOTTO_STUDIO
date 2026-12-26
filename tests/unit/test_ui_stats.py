"""Special / second-zone panels without data. The figures need draws and are not tested (D-086)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


def open_page() -> AppTest:
    app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()
    return app.segmented_control(key="w_page").set_value("歷史統計").run()


class ExtraPanelTest(unittest.TestCase):
    def test_without_data_no_figures(self) -> None:
        app = open_page()
        self.assertEqual([e.value for e in app.exception], [])
        self.assertEqual(len(app.table), 0)
        self.assertEqual(len([i for i in app.info if i.value.startswith("尚未啟用")]), 3)

if __name__ == "__main__":
    unittest.main()

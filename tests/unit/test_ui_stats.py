"""Special / second-zone panels. The history here is ABSTRACT TEST INPUT, not draws."""
from __future__ import annotations

import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.domain import Draw  # noqa: E402


def abstract_history(game: str) -> tuple[Draw, ...]:
    """Patterned values with 1900 dates, never to be presented as draw records."""
    return tuple(Draw(f"ABSTRACT-{i:03d}", (date(1900, 1, 1) + timedelta(days=i)).isoformat(),
                      (1, 2, 3, 4, 5, 6), 7 + i % 2 if game == "L" else 1 + i % 2)
                 for i in range(60))


def open_page() -> AppTest:
    app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()
    return app.segmented_control(key="w_page").set_value("歷史統計").run()


def panels(app: AppTest) -> list:
    return [t.value for t in app.table if "冷熱" in t.value.columns]


class ExtraPanelTest(unittest.TestCase):
    def test_without_data_no_figures(self) -> None:
        app = open_page()
        self.assertEqual([e.value for e in app.exception], [])
        self.assertEqual(len(app.table), 0)
        self.assertEqual(len([i for i in app.info if i.value.startswith("尚未啟用")]), 3)

    def test_parameters_are_independent(self) -> None:
        with mock.patch("lotto_studio.ui.stats_view.history", abstract_history):
            app = open_page()
            self.assertEqual([e.value for e in app.exception], [])
            special, second = panels(app)
            self.assertEqual((len(special), len(second)), (49, 8))
            self.assertEqual(second["遺漏"].iloc[-1], "未出現")  # never 0 for unseen numbers
            self.assertEqual((app.number_input(key="w_x_L_hot_n").value,
                              app.number_input(key="w_x_P_hot_n").value), (9, 2))
            app.number_input(key="w_x_P_hot_n").set_value(3).run()
            self.assertEqual(app.number_input(key="w_x_L_hot_n").value, 9)
            self.assertEqual(sum(panels(app)[1]["冷熱"] == "熱"), 3)
            app.number_input(key="w_x_P_cold_n").set_value(7).run()
            self.assertTrue(any("設定有誤" in e.value for e in app.error))


if __name__ == "__main__":
    unittest.main()

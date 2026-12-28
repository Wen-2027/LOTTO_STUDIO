"""T-96：首頁（策略選號）第一次畫面不匯入其他頁面的模組。在新行程量，不受其他測試已匯入的影響。"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

LATER = ["lotto_studio.backtest", "lotto_studio.stats"] + [f"lotto_studio.ui.{name}" for name in (
    "backtest_view", "batch_view", "bought_view", "compare_view", "health_view",
    "main_stats_view", "prize_view", "research_view", "stats_view")]

PROBE = """
import sys
from streamlit.testing.v1 import AppTest
app = AppTest.from_file("streamlit_app.py", default_timeout=60).run()
assert not app.exception, app.exception
assert app.session_state["w_page"] == "策略選號"
print(",".join(name for name in sys.argv[1:] if name in sys.modules))
"""


class ColdStartImportTest(unittest.TestCase):
    def test_first_page_does_not_import_other_pages(self) -> None:
        env = {k: v for k, v in os.environ.items() if not k.startswith("LOTTO_")}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        done = subprocess.run([sys.executable, "-c", PROBE, *LATER], cwd=ROOT, env=env,
                              capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()

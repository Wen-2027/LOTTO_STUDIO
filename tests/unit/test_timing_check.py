"""T-50: the timing tool, run for real with no history (no draw is made up)."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import timing_check  # noqa: E402

TOOL = str(ROOT / "scripts" / "timing_check.py")


def run_tool(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", TOOL, *args],
                          capture_output=True, timeout=120, check=False)


class TimingCheckTests(unittest.TestCase):
    def test_alone_and_together_are_both_timed(self) -> None:
        lines = timing_check.measure("P", [], 1)  # only history-free conditions can run
        self.assertEqual(len(lines), 4)
        self.assertIn("P 單獨 m=5：次數 1，", lines[0])
        self.assertIn("P 併發組的短請求 m=1：次數 3，", lines[3])
        self.assertRegex(lines[3], "送出時長請求仍在跑 [01]／1 組$")
        for text in lines:
            self.assertIn("FEASIBLE=", text)

    def test_no_data_is_said_and_ends_with_3(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            done = run_tool("--data-dir", folder, "--one-core")
        self.assertEqual(done.returncode, 3, done.stderr[-500:])

    def test_an_unreadable_file_names_only_the_kind_of_error(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "observations").mkdir()
            (Path(folder) / "observations" / "draws_L.csv").write_bytes(b"")
            done = run_tool("--data-dir", folder)
        self.assertEqual(done.returncode, 2, done.stderr[-500:])
        self.assertNotIn(b"Traceback", done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()

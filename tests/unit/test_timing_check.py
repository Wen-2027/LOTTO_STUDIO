"""T-50: the timing tool, run for real with no history (no draw is made up)."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import timing_check  # noqa: E402

from lotto_studio.data import draws  # noqa: E402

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

    def test_header_only_files_are_no_data_and_one_game_is_never_a_full_pass(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "observations").mkdir()
            for game in ("L", "P"):
                (Path(folder) / "observations" / f"draws_{game}.csv").write_bytes(
                    (",".join(draws.CANONICAL) + "\n").encode())
            done = run_tool("--data-dir", folder)
        self.assertEqual(done.returncode, 3, done.stdout[-500:])
        self.assertIn("未全部量測（L、P 沒有資料）", done.stdout.decode("utf-8"))
        self.assertRegex(done.stdout.decode("utf-8"), r"行程記憶體峰值 [1-9][0-9]* MiB")
        self.assertEqual(timing_check.ending([]), ("", 0))
        for game in ("L", "P"):
            self.assertEqual(timing_check.ending([game])[1], 3)

    @unittest.skipUnless(sys.platform in ("linux", "win32"), "no known source")
    def test_peak_memory_is_read_here_and_unknown_where_it_cannot_be(self) -> None:
        self.assertGreater(timing_check.peak_memory(), 2**20)
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch("ctypes.WinDLL", side_effect=OSError, create=True):
            self.assertIsNone(timing_check.peak_memory())
        self.assertIn("行程記憶體峰值 unknown（", timing_check.memory_line(None))

    def test_an_unreadable_file_names_only_the_kind_of_error(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "observations").mkdir()
            (Path(folder) / "observations" / "draws_L.csv").write_bytes(b"")
            done = run_tool("--data-dir", folder)
        self.assertEqual(done.returncode, 2, done.stderr[-500:])
        self.assertNotIn(b"Traceback", done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()

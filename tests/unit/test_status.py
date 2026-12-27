"""tools/status.py on the real record, the real paths and this checkout's head (D-089).

No comment, pull request, repository or record is made up; the checks that needed them are
preserved, not run, under the pending register.
"""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import status  # noqa: E402


class RulingsTest(unittest.TestCase):
    def test_no_comment_means_nothing_to_answer(self) -> None:
        self.assertEqual(status.unanswered([]), [])

    def test_only_a_hold_stops_a_merge(self) -> None:
        self.assertFalse(status.holds([]))
        for words in ("停併", "暫停併入", "暫停合併", "暫緩併入", "不得合併", "停止整合",
                      "暫停相關整合", "先不併"):
            self.assertTrue(status.HOLD.search(words), words)
        for words in ("一般通知", "併入後發布", "不要重拍。併入照舊"):
            self.assertFalse(status.HOLD.search(words), words)

    def test_the_markers_are_read_at_the_start_only(self) -> None:
        self.assertTrue(status.CHIEF.match("[L-A00｜"))
        self.assertTrue(status.ANSWER.match("[L-A04][ACK＋"))
        self.assertFalse(status.ANSWER.match("[L-A04][回報]"))
        self.assertFalse(status.CHIEF.match("[L-A04] 回覆 [L-A00]"))


class RiskTest(unittest.TestCase):
    def test_the_highest_level_wins_and_what_is_not_named_is_core(self) -> None:
        for level, *paths in (
                (status.LOW, "README.md", "BLUEPRINT.md"),
                (status.GENERAL, "README.md", "src/lotto_studio/ui/charts.py"),
                (status.GENERAL, "tests/unit/test_ui_app.py"), (status.GENERAL, "UI_UX.md"),
                *((status.CORE, "README.md", path) for path in (
                    "src/lotto_studio/engine/api.py", "src/lotto_studio/domain/prizes.py",
                    "src/lotto_studio/backtest/walk.py", "src/lotto_studio/data/bundle.py",
                    *(f"src/lotto_studio/ui/{name}" for name in (
                        "remote.js", "remote.py", "local_data.py", "prize.py", "batch_prize.py",
                        "analysis.py", "panel.py", "selection.py", "limits.py", "pass_ratio.py",
                        "upload_guard.py", "stats_view.py", "main_stats_view.py", "profile.py",
                        "records.py", "app.py")),
                    "CHECKPOINT.md",
                    "src/lotto_studio/stats/main.py", "scripts/data_cli.py", "requirements.txt",
                    "deploy/nas/README.md", "tools/status.py", ".github/workflows/ci.yml",
                    "GOVERNANCE.md", "SPEC.md", "DECISION_LOG.md")),
                (status.CORE,)):
            with self.subTest(paths=paths):
                self.assertTrue(all((ROOT / path).is_file() for path in paths))
                self.assertEqual(status.risk(paths), level)

    def test_every_program_file_that_decides_numbers_or_moves_data_is_core(self) -> None:
        for folder in ("engine", "domain", "stats", "backtest", "data"):
            for path in (ROOT / "src/lotto_studio" / folder).rglob("*.py"):
                self.assertEqual(status.risk([path.relative_to(ROOT).as_posix()]), status.CORE)


class TextTest(unittest.TestCase):
    def test_the_real_record_has_the_part(self) -> None:
        text = (ROOT / status.NAME).read_text(encoding="utf-8")
        self.assertNotIn(status.START, status.replaced(text, ""))  # raises unless marked once

    def test_only_the_marked_part_of_the_real_record_is_replaced(self) -> None:
        text = (ROOT / status.NAME).read_text(encoding="utf-8")
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                              capture_output=True, text=True).stdout.strip()
        new = status.replaced(text, status.table([], [], head))
        self.assertEqual(status.replaced(new, ""), status.replaced(text, ""))
        self.assertEqual(status.replaced(new, status.table([], [], head)), new)


if __name__ == "__main__":
    unittest.main()

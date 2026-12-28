"""Owner's PC tool: what runs without any made-up folder, key or snapshot (D-089)."""
from __future__ import annotations

import ast
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "deploy" / "nas")]

from nas_run import code_digest, hands_off  # noqa: E402

TOOL = ROOT / "deploy" / "nas" / "owner_pc.py"


class OwnerPcTest(unittest.TestCase):
    def test_needs_no_installed_packages(self) -> None:
        """The PC's plain Python runs it: pandas and the like must not be imported."""
        code = ("import sys;sys.path.insert(0,sys.argv[1]);import owner_pc;"
                "sys.exit(any(m in sys.modules for m in ('pandas','numpy')))")
        done = subprocess.run([sys.executable, "-c", code, str(ROOT / "deploy" / "nas")])
        self.assertEqual(done.returncode, 0)

    def test_every_question_goes_through_the_interruption_guard(self) -> None:
        """Static: input and getpass are only handed to typed(), never called by themselves."""
        calls = [node for node in ast.walk(ast.parse(TOOL.read_text("utf-8")))
                 if isinstance(node, ast.Call)]
        direct = [ast.unparse(node) for node in calls
                  if ast.unparse(node.func) in ("input", "getpass.getpass")]
        self.assertEqual(direct, [])
        guarded = [ast.unparse(node.args[0]) for node in calls
                   if ast.unparse(node.func) == "typed"]
        self.assertEqual(sorted(guarded), ["getpass.getpass"] * 4 + ["input"])


@unittest.skipIf(os.name == "nt", "Windows getpass reads the console, not the closed input")
class InterruptedInputTest(unittest.TestCase):
    """The real program, its input really at the end: no terminal and nothing to read."""

    def tool(self, *argv: str) -> subprocess.CompletedProcess:
        browser = f'"{sys.executable}" -I -c pass %s'  # nothing opens on the screen
        return subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(TOOL), *argv],
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=120,
            start_new_session=True,  # no /dev/tty for getpass to fall back on
            env={**os.environ, "BROWSER": browser})

    def test_a_hidden_question_stops_without_a_traceback(self) -> None:
        done = self.tool("check-store", "--repo", "Wen-2027/LOTTO_STUDIO")
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("停止：輸入中斷", done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_the_run_still_writes_its_report(self) -> None:
        if hands_off(datetime.now(timezone.utc)):
            self.skipTest("reserved hours: run does not start")
        head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], check=True,
                              capture_output=True, text=True).stdout.strip()
        with tempfile.TemporaryDirectory() as temp:  # empty: the first question comes
            done = self.tool("run", "--sha", head, "--digest", code_digest(ROOT),
                             "--work", temp, "--kept", temp)
            self.assertEqual(done.returncode, 1, done.stderr)
            self.assertIn("停止：輸入中斷", done.stderr)
            self.assertNotIn("Traceback", done.stderr)
            reports = list(Path(temp).glob("report-*.txt"))
            self.assertEqual(len(reports), 1, done.stdout)
            report = reports[0].read_text("utf-8")
        self.assertIn("結果 STOP 1\n", report)
        self.assertIn("步驟 前置=失敗\n", report)


if __name__ == "__main__":
    unittest.main()

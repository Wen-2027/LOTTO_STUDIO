"""Acceptance tool: the refusals that need no archive or imported data (D-089).

Real empty temporary directories, this repository's own paths and a decision link that
DECISION_LOG.md really records. No archive, row or error is made up.
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts"):
    sys.path.insert(0, str(ROOT / extra))

import acceptance_checks  # noqa: E402
import data_cli  # noqa: E402

DECISION = re.search(r"https://github\.com/Wen-2027/LOTTO_STUDIO/issues/\d+#issuecomment-\d+",
                     (ROOT / "DECISION_LOG.md").read_text("utf-8"))[0]


class AcceptanceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.zips, self.data = Path(self.tmp.name) / "zips", Path(self.tmp.name) / "data"
        self.zips.mkdir()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def cli(self, *extra: str) -> tuple[int, str, dict]:
        out, err = io.StringIO(), io.StringIO()
        report = Path(self.tmp.name) / "report.json"
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = data_cli.main([
                "--data-dir", str(self.data), "accept", "--zips", str(self.zips),
                "--decision", DECISION, "--backtest-periods", "3", "--report", str(report),
                *extra])
        body = json.loads(report.read_text("utf-8")) if report.is_file() else {}
        return code, out.getvalue() + err.getvalue(), body

    def recheck(self, *extra: str) -> tuple[int, str, dict]:
        out, err = io.StringIO(), io.StringIO()
        report = Path(self.tmp.name) / "again.json"
        report.unlink(missing_ok=True)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = data_cli.main([
                "--data-dir", str(self.data), "recheck", "--backtest-periods", "3",
                "--report", str(report), *extra])
        body = json.loads(report.read_text("utf-8")) if report.is_file() else {}
        return code, out.getvalue() + err.getvalue(), body

    def test_ticket_ceilings_follow_spec_2(self) -> None:
        self.assertEqual([acceptance_checks.ticket_ceiling(g) for g in ("L", "P")], [8, 6])

    def test_refuses_without_input_or_inside_the_repository(self) -> None:
        for extra in ((), ("--zips", str(ROOT / "tests"))):
            code, printed, report = self.cli(*extra)
            with self.subTest(extra=extra):
                self.assertEqual((code, report), (1, {}), printed)
        self.assertFalse((self.data / "manifest.jsonl").exists())

    def test_recheck_refuses_without_imported_data_or_inside_the_repository(self) -> None:
        code, printed, body = self.recheck()
        self.assertEqual((code, body, self.data.exists()), (1, {}, False), printed)
        self.assertIn("used for accept", printed)
        self.assertNotIn(self.tmp.name, printed)
        self.data = ROOT / "tests"
        code, printed, body = self.recheck()
        self.assertEqual((code, body), (1, {}), printed)
        self.assertIn("inside the repository", printed)


if __name__ == "__main__":
    unittest.main()

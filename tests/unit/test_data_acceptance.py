"""One-shot acceptance (T-70): what it refuses, without any draw record (D-086).

An archive here holds opaque bytes. What the report measures on imported data is not tested.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts"):
    sys.path.insert(0, str(ROOT / extra))

import acceptance_checks  # noqa: E402
import pandas as pd  # noqa: E402
import data_cli  # noqa: E402
import owner_acceptance  # noqa: E402

DECISION = "https://github.com/Wen-2027/LOTTO_STUDIO/issues/999#issuecomment-1"  # abstract


def make_zip(path: Path) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("abstract.txt", b"abstract")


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

    def test_unexpected_errors_withhold_details(self) -> None:
        self.assertNotIn("SECRET123", owner_acceptance._safe_reason(KeyError("SECRET123")))
        self.assertNotIn("/home", owner_acceptance._safe_reason(
            PermissionError(13, "Permission denied", "/home/someone/x.zip")))

    def test_broken_and_unmatched_archives_are_explained_without_their_content(self) -> None:
        make_zip(self.zips / "2099.zip")  # no member of either game
        (self.zips / "2098.zip").write_bytes(b"SECRET123")
        make_zip(self.zips / "latest (1).zip")
        code, printed, report = self.cli()
        self.assertEqual(code, 1)
        stages = {(f["file"], f["stage"]) for f in report["failures"]}
        self.assertLessEqual({("2098.zip", "register"), ("latest (1).zip", "register")}, stages)
        self.assertNotIn("SECRET123", printed + json.dumps(report, ensure_ascii=False))
        self.assertEqual(report["games"], {g: {"skipped": "no data imported"} for g in ("L", "P")})

    def test_refuses_without_input_or_inside_the_repository(self) -> None:
        for extra in ((), ("--zips", str(ROOT / "tests"))):
            code, printed, report = self.cli(*extra)
            with self.subTest(extra=extra):
                self.assertEqual((code, report), (1, {}), printed)
        make_zip(self.zips / "2099.zip")
        code, printed, report = self.cli("--decision", "https://example.invalid/x")
        self.assertEqual((code, report), (1, {}))
        self.assertIn("--decision must be", printed)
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

    def test_corroborated_boundaries_are_reported(self) -> None:
        keys = ("status", "rows", "verified_rows", "single_source_rows", "owner_supplied_rows",
                "rights_fully_verified", "notes", "earliest", "latest", "unverified_boundaries",
                "calendar_version", "segments", "missing_extra", "missing",
                "quarantined_periods", "integrity_errors")
        health = dict.fromkeys(keys)
        periods = pd.Series([], dtype="string")
        self.assertIsNone(owner_acceptance._health(health, periods)["corroborated_boundaries"])
        health["corroborated_boundaries"] = marker = object()  # only handed on
        self.assertIs(owner_acceptance._health(health, periods)["corroborated_boundaries"], marker)


if __name__ == "__main__":
    unittest.main()

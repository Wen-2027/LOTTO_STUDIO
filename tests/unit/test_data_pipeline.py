"""Data pipeline checks that need no fabricated input (D-089).

Empty tables, real repository paths, the product's own constants and source files. Everything
that fed the pipeline made-up responses, pages, archives or rows is preserved, not run, under
the pending register.
"""
from __future__ import annotations

import contextlib
import io
import re
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools"))

import pandas as pd  # noqa: E402

import check_repo  # noqa: E402
import data_cli  # noqa: E402

from lotto_studio.data import bundle, download, draws, quality, schedule  # noqa: E402
from lotto_studio.data.archive import ArchiveError, read_members  # noqa: E402
from lotto_studio.data.fetch import AccessDenied, FetchError  # noqa: E402

COLS = ("period", "draw_date", *draws.MAIN, "extra")
MAPPING = {c: c for c in COLS}


def table() -> pd.DataFrame:
    """A table with the columns and no row."""
    return pd.DataFrame(columns=list(COLS), dtype="string")


HEADER_ONLY = (",".join(draws.CANONICAL) + "\n").encode()


class DrawTest(unittest.TestCase):
    def test_canonical_header_only(self) -> None:
        self.assertTrue(draws.load_canonical(HEADER_ONLY).empty)

    def test_no_default_mapping(self) -> None:
        with self.assertRaises(draws.DataError):
            draws.normalise(table(), "L", {}, "%Y-%m-%d", download.SOURCE_ID, "")

    def test_empty_data_is_refused(self) -> None:
        with self.assertRaisesRegex(draws.DataError, "no rows"):
            draws.normalise(table(), "L", MAPPING, "%Y-%m-%d", download.SOURCE_ID, "")
        with self.assertRaisesRegex(draws.DataError, "no observations"):
            quality.assess(draws.load_canonical(HEADER_ONLY))

    def test_gaps_are_unknown_without_periods(self) -> None:
        self.assertIsNone(draws.missing_periods(pd.Series([], dtype="string")))


class YearFailureTest(unittest.TestCase):
    """Which failure of one yearly file lets the other years go on: the decision alone. The
    download loop has not been run with a failing file."""

    def test_only_an_absent_or_unusable_file_is_passed_over(self) -> None:
        with self.assertRaises(ArchiveError) as empty:
            read_members(b"")
        for exc in (empty.exception, FetchError("", 404), FetchError("", 410)):
            self.assertTrue(download._one_file_only(exc), exc)
        for exc in (AccessDenied(""), AccessDenied("", 404), FetchError(""),
                    FetchError("", 404, 30.0), *(FetchError("", code)
                                                 for code in (429, 500, 502, 503, 504))):
            self.assertFalse(download._one_file_only(exc), (exc.status, exc.retry_after))


class DataDirTest(unittest.TestCase):
    def test_repository_paths(self) -> None:
        """This repository's own paths; nothing is created."""
        data_cli.check_data_dir(ROOT / "data", ROOT)
        for bad in (ROOT, ROOT / "tests", ROOT / "data" / ".." / "tests"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                data_cli.check_data_dir(bad, ROOT)

    def test_cli_refuses_before_writing(self) -> None:
        target = ROOT / "tests" / "unit"
        errors = io.StringIO()
        with mock.patch.object(data_cli, "Fetcher", side_effect=AssertionError) as fetcher, \
                contextlib.redirect_stderr(errors):
            self.assertEqual(data_cli.main(["--data-dir", str(target), "index"]), 1)
        fetcher.assert_not_called()
        self.assertIn("--data-dir", errors.getvalue())
        self.assertFalse((target / "manifest.jsonl").exists())


class RegistryTest(unittest.TestCase):
    def test_real_registry(self) -> None:
        source = quality.SOURCES[download.SOURCE_ID]
        self.assertTrue(source.analysis_confirmed)
        self.assertFalse(source.redistribution_confirmed)
        self.assertTrue(source.download_confirmed)
        for key in (download.SOURCE_ID, download.OWNER_SOURCE_ID):
            item = quality.SOURCES[key]
            self.assertFalse(item.redistribution_confirmed)
            self.assertFalse(item.rights_fully_verified)
            self.assertIn("D-031", item.basis)
            self.assertIn("授權未完全核實", item.basis)


class NoRedistributionTest(unittest.TestCase):
    """Until redistribution is confirmed, no draw data may leave the local data/."""

    def test_no_source_allows_redistribution(self) -> None:
        self.assertEqual([k for k, s in quality.SOURCES.items() if s.redistribution_confirmed], [])

    def test_repository_refuses_data_files(self) -> None:
        self.assertIn("/data/", (ROOT / ".gitignore").read_text("utf-8").splitlines())
        for name in (*bundle.MEMBERS, *bundle.DAILY):  # the product's own data paths
            with self.subTest(name=name):
                self.assertFalse(check_repo.is_allowed(f"data/{name}"))

    def test_app_does_not_read_the_data_layer(self) -> None:
        """Only the loaders of the user's own private data may import data/ (D-041, D-081).

        local_data is for the local machine only: it needs an environment variable and a
        loopback server.address (see test_ui_local_data). remote takes what the visitor's
        own browser brings, for that session only (see test_ui_remote_data). deploy_data reads
        the signed bundle beside the app, which only the private deployment has (D-094, see
        test_deploy_cloud).
        """
        pattern = re.compile(r"lotto_studio\.data\b|from \.+data\b|from \.+ import [^\n]*\bdata\b")
        files = [ROOT / "streamlit_app.py", *(ROOT / "src" / "lotto_studio").rglob("*.py")]
        users = [f.relative_to(ROOT).as_posix() for f in files
                 if f.parent.name != "data" and pattern.search(f.read_text("utf-8"))]
        self.assertEqual(sorted(users), ["src/lotto_studio/ui/deploy_data.py",
                                         "src/lotto_studio/ui/local_data.py",
                                         "src/lotto_studio/ui/remote.py"])


class OfficialCalendarTest(unittest.TestCase):
    """Announced schedule facts only; no draw results."""

    def test_announced_period_numbers_are_reproduced(self) -> None:
        cal = schedule.CALENDARS["L"]
        for year in schedule.LOTTO_ADDED:
            for day, sequence in schedule.announced(year):
                days = cal._days(date(day.year, 1, 1), day)
                with self.subTest(day=day):
                    self.assertEqual((len(days), days[-1]), (sequence, day))


if __name__ == "__main__":
    unittest.main()

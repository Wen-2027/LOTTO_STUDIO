"""One-shot acceptance (T-70). Every draw here is MADE UP for the test (ROC year 999)."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts"):
    sys.path.insert(0, str(ROOT / extra))

import data_cli  # noqa: E402
import owner_acceptance  # noqa: E402

DECISION = "https://github.com/Wen-2027/LOTTO_STUDIO/issues/999#issuecomment-1"  # abstract
FORBIDDEN_KEYS = {"frequency", "gaps", "never_seen", "overdue", "hot", "cold", "cooccurrence",
                  "zone_numbers", "sums", "missing", "quarantined_periods", "tickets_detail",
                  "time_limited_period_ids", "refine_limited_period_ids"}


def numbers(game: str, i: int) -> tuple[list[int], int]:
    pool, step = (49, 7) if game == "L" else (38, 6)
    main = sorted((i * 5 + j * step) % pool + 1 for j in range(6))
    return main, ((i * 5 + 43) % 49 + 1 if game == "L" else i % 8 + 1)


def csv_text(game: str, count: int, spoil: str | None = None) -> str:
    second = "特別號" if game == "L" else "第二區"
    lines = ["期別,開獎日期," + ",".join(f"獎號{i}" for i in range(1, 7)) + f",{second}"]
    for i in range(count):
        main, extra = numbers(game, i)
        cells = [str(x) for x in main]
        if spoil is not None and i == 3:
            cells[0] = spoil
        day = date(2000, 1, 1) + timedelta(days=i)
        lines.append(f"999{i + 1:06d},{day:%Y/%m/%d}," + ",".join(cells) + f",{extra}")
    return "\ufeff" + "\n".join(lines) + "\n"


def make_zip(path: Path, **members: str) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in members.items():
            archive.writestr(f"{name}_999.csv", text.encode("utf-8"))


def walk(value: object):
    yield value
    for child in (value.values() if isinstance(value, dict)
                  else value if isinstance(value, list) else ()):
        yield from walk(child)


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

    def test_end_to_end_is_repeatable_and_aggregate_only(self) -> None:
        make_zip(self.zips / "2099.zip", 大樂透=csv_text("L", 60), 威力彩=csv_text("P", 60))
        # The 50-period floor is lowered so the engine only has to run 3 periods here.
        floor = mock.patch.object(owner_acceptance, "MIN_REPORT_PERIODS", 3)
        floor.start()
        self.addCleanup(floor.stop)
        code, _, first = self.cli()
        self.assertEqual((code, first["failures"]), (0, []))
        for game in ("L", "P"):
            block = first["games"][game]
            self.assertEqual((block["health"]["rows"], block["health"]["verified_rows"]),
                             (60, 60))
            self.assertIn("授權未完全核實", "".join(block["health"]["notes"]))
            self.assertEqual(block["statistics"]["periods"], 60)
            self.assertIn("p_value", block["statistics"]["uniformity"])
            self.assertIn("p_value", block["statistics"]["extra_uniformity"])
            self.assertEqual(block["backtest"]["judged_periods"], 3, block["backtest"])
        self.assertEqual(len(first["files"][0]["sha256"]), 64)
        manifest = (self.data / "manifest.jsonl").read_text("utf-8")
        code, _, again = self.cli()
        self.assertEqual(code, 0)
        self.assertEqual((self.data / "manifest.jsonl").read_text("utf-8"), manifest)
        self.assertEqual(again["games"]["L"]["health"], first["games"]["L"]["health"])

        drawn = {tuple(numbers(g, i)[0]) for g in ("L", "P") for i in range(60)}
        for node in walk(first):
            if isinstance(node, dict):
                self.assertEqual(FORBIDDEN_KEYS & set(node), set())
            elif isinstance(node, list) and len(node) == 6 and all(type(x) is int for x in node):
                self.assertNotIn(tuple(node), drawn)
        self.assertNotIn(self.tmp.name, json.dumps(first))

    def test_short_backtest_is_not_reported(self) -> None:
        make_zip(self.zips / "2099.zip", 大樂透=csv_text("L", 60))
        with mock.patch.object(owner_acceptance, "EngineStrategy") as engine:
            code, _, body = self.cli()
        engine.assert_not_called()
        self.assertEqual(code, 0, body)
        self.assertIn("skipped", body["games"]["L"]["backtest"])
        self.assertNotIn("hit_counts", json.dumps(body["games"]["L"]))

    def test_bad_files_are_explained_without_their_content(self) -> None:
        make_zip(self.zips / "2097.zip", 大樂透=csv_text("L", 10, spoil="SECRET123"))
        make_zip(self.zips / "2099.zip", 大樂透=csv_text("L", 10))
        (self.zips / "2098.zip").write_bytes(b"SECRET123")
        make_zip(self.zips / "latest (1).zip", 大樂透=csv_text("L", 10))
        code, printed, report = self.cli()
        self.assertEqual(code, 1)
        stages = {(f["file"], f["stage"]) for f in report["failures"]}
        self.assertEqual(stages, {("2097.zip", "import"), ("2098.zip", "register"),
                                  ("latest (1).zip", "register")})
        self.assertNotIn("SECRET123", printed + json.dumps(report, ensure_ascii=False))
        self.assertEqual(report["files"][-2]["imported"], {"L": "ok", "P": "no_member"})
        self.assertEqual(report["years"],
                         {"received": [2097, 2099], "missing_between": [2098]})
        block = report["games"]["L"]
        self.assertIn("fewer than", block["statistics"]["skipped"])
        self.assertEqual(report["games"]["P"], {"skipped": "no data imported"})

    def test_unexpected_errors_withhold_details(self) -> None:
        self.assertNotIn("SECRET123", owner_acceptance._safe_reason(KeyError("SECRET123")))
        self.assertNotIn("/home", owner_acceptance._safe_reason(
            PermissionError(13, "Permission denied", "/home/someone/x.zip")))

    def test_refuses_without_input_or_inside_the_repository(self) -> None:
        for extra in ((), ("--zips", str(ROOT / "tests"))):
            code, printed, report = self.cli(*extra)
            with self.subTest(extra=extra):
                self.assertEqual((code, report), (1, {}), printed)
        make_zip(self.zips / "2099.zip", 大樂透=csv_text("L", 10))
        code, printed, report = self.cli("--decision", "https://example.invalid/x")
        self.assertEqual((code, report), (1, {}))
        self.assertIn("--decision must be", printed)
        self.assertFalse((self.data / "manifest.jsonl").exists())


if __name__ == "__main__":
    unittest.main()

"""One-shot acceptance (T-70). Every draw here is MADE UP for the test (ROC year 999)."""
from __future__ import annotations

import contextlib
import dataclasses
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

import acceptance_checks  # noqa: E402
import pandas as pd  # noqa: E402
import data_cli  # noqa: E402
import owner_acceptance  # noqa: E402
from lotto_studio.backtest import EngineStrategy  # noqa: E402
from lotto_studio.domain.models import Draw, Ticket  # noqa: E402
from lotto_studio.stats import main_statistics  # noqa: E402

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
        for target, name, value in ((owner_acceptance, "MIN_REPORT_PERIODS", 3),
                                    (acceptance_checks, "RECENT_PERIODS", 2)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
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
            self.assertNotIn("feasibility_latest_segment", block)  # one run: already covered
            self.assert_new_measurements(block, ticket_ceiling=8 if game == "L" else 6)
        self.assertEqual((first["report_version"], len(first["tool"]["code_digest"])), (2, 64))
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

    def stored(self) -> dict[str, bytes]:
        return {p.relative_to(self.data).as_posix(): p.read_bytes() if p.is_file() else b""
                for p in self.data.rglob("*")}

    def test_recheck_measures_the_stored_data_without_zips_or_writes(self) -> None:
        make_zip(self.zips / "2099.zip", 大樂透=csv_text("L", 60), 威力彩=csv_text("P", 60))
        for target, name, value in ((owner_acceptance, "MIN_REPORT_PERIODS", 3),
                                    (acceptance_checks, "RECENT_PERIODS", 1)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        code, _, first = self.cli()
        self.assertEqual(code, 0, first)
        (self.zips / "2099.zip").unlink()
        before = self.stored()
        with mock.patch.object(owner_acceptance, "import_csv") as imported:
            code, _, again = self.recheck()
        imported.assert_not_called()
        self.assertEqual((code, again["failures"], self.stored()), (0, [], before))
        self.assertEqual((again["mode"], again["parameters"]["games"], list(again["games"])),
                         ("recheck", ["P"], ["P"]))
        self.assertEqual(again["files"],
                         [{"file": "2099.zip", "sha256": first["files"][0]["sha256"]}])
        self.assertEqual(again["tool"]["code_digest"], first["tool"]["code_digest"])
        self.assertIn("corroborated_boundaries", again["games"]["P"]["health"])
        self.assertEqual(again["games"]["P"]["health"], first["games"]["P"]["health"])
        for key in ("segment_used", "statistics", "calendar_evidence"):
            self.assertEqual(again["games"]["P"][key], first["games"]["P"][key])
        self.assertEqual(again["games"]["P"]["backtest"]["judged_periods"], 3)
        self.assertIn("m=6", again["games"]["P"]["feasibility"])
        drawn = {tuple(numbers("P", i)[0]) for i in range(60)}
        for node in walk(again):
            if isinstance(node, dict):
                self.assertEqual(FORBIDDEN_KEYS & set(node), set())
            elif isinstance(node, list) and len(node) == 6 and all(type(x) is int for x in node):
                self.assertNotIn(tuple(node), drawn)
        self.assertNotIn(self.tmp.name, json.dumps(again))

    def test_recheck_keeps_the_floor_and_takes_chosen_games(self) -> None:
        make_zip(self.zips / "2099.zip", 大樂透=csv_text("L", 10))
        self.assertEqual(self.cli()[0], 0)
        code, _, body = self.recheck("--game", "L")
        self.assertEqual((code, list(body["games"])), (0, ["L"]))
        for key in ("statistics", "backtest", "feasibility"):
            self.assertIn("fewer than 50", body["games"]["L"][key]["skipped"])
        # Without --report the file goes to reports/, under its own name.
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(data_cli.main(
                ["--data-dir", str(self.data), "recheck", "--game", "L"]), 0)
        self.assertEqual(len(list((self.data / "reports").glob("recheck-*.json"))), 1)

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
        periods = pd.Series(["999000001"])
        self.assertIsNone(owner_acceptance._health(health, periods)["corroborated_boundaries"])
        health["corroborated_boundaries"] = [998]
        self.assertEqual(
            owner_acceptance._health(health, periods)["corroborated_boundaries"], [998])

    def assert_new_measurements(self, block: dict, ticket_ceiling: int) -> None:
        """D-048: what T-38, T-47, T-48 and T-53 are accepted on."""
        health = block["health"]
        self.assertEqual((health["missing_period_ids"], health["rows_by_year"]), ([], {"999": 60}))
        evidence = block["calendar_evidence"]["999"]
        self.assertEqual((sum(evidence["weekdays"].values()), evidence["last_sequence"],
                          evidence["calendar_year_end"]), (60, 60, None))
        statistics = block["statistics"]
        self.assertEqual((len(statistics["cross_check"]), set(statistics["cross_check"].values())),
                         (8, {True}))
        for part in statistics["special"].values():
            self.assertEqual(set(part["cross_check"].values()), {True}, part)
        backtest = block["backtest"]
        self.assertEqual((backtest["leakage_and_repeat"]["passed"],
                          backtest["leakage_and_repeat"]["different"]), (True, 0))
        self.assertIn("within", backtest["random_control"])
        feasibility = block["feasibility"]
        self.assertEqual(set(feasibility), {"note", "m=5", f"m={ticket_ceiling}"})
        for m, past in ((5, 3), (ticket_ceiling, 2)):   # m=5 reuses the back-test's runs
            part = feasibility[f"m={m}"]
            self.assertIsInstance(part["latest"]["tickets"], int)
            self.assertGreater(part["latest"]["feasible"], 0)
            self.assertIn("steps", part["latest"])
            self.assertIn("S13", part["latest"]["suspended"])   # 60 draws < W=500
            self.assertEqual(part["past_periods"]["runs"], past)
            self.assertIn("relaxation_steps", part["past_periods"])

    def test_gaps_are_listed_by_period_identifier(self) -> None:
        lines = csv_text("L", 10).splitlines(keepends=True)
        make_zip(self.zips / "2099.zip", 大樂透="".join(lines[:4] + lines[5:]))
        code, _, body = self.cli()
        self.assertEqual(code, 0, body)
        health = body["games"]["L"]["health"]
        self.assertEqual((health["missing_periods"], health["missing_period_ids"]),
                         (1, ["999000004"]))
        self.assertIn("skipped", body["games"]["L"]["feasibility"])

    def test_the_newest_run_is_measured_when_it_is_not_the_longest(self) -> None:
        lines = csv_text("L", 12).splitlines(keepends=True)
        make_zip(self.zips / "2099.zip", 大樂透="".join(lines[:9] + lines[10:]))  # no 000009
        for target, name, value in ((owner_acceptance, "MIN_REPORT_PERIODS", 3),
                                    (acceptance_checks, "RECENT_PERIODS", 1)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        code, _, body = self.cli()
        self.assertEqual((code, body["failures"]), (0, []))
        block = body["games"]["L"]
        self.assertEqual(block["segment_used"]["last_period"], "999000008")
        self.assertEqual(block["latest_segment_used"]["first_period"], "999000010")
        self.assertEqual(block["statistics_latest_segment"]["periods"], 3)
        self.assertEqual(block["backtest_latest_segment"]["skipped"],
                         "fewer than 3 judged periods")  # 3 draws: only 2 can be judged
        newest = block["feasibility_latest_segment"]
        self.assertEqual(newest["m=8"]["past_periods"]["runs"], 1)
        self.assertEqual(newest["m=5"]["latest"]["tickets"], 5)

    def test_a_mismatch_on_the_newest_run_only_says_which_run(self) -> None:
        lines = csv_text("L", 12).splitlines(keepends=True)
        make_zip(self.zips / "2099.zip", 大樂透="".join(lines[:9] + lines[10:]))  # no 000009

        def only_newest(history: list[Draw], *_: object) -> dict[str, bool]:
            return {"sums_match": history[0].period != "999000010"}

        with mock.patch.object(owner_acceptance, "MIN_REPORT_PERIODS", 3), \
                mock.patch.object(acceptance_checks, "RECENT_PERIODS", 1), \
                mock.patch.object(acceptance_checks, "cross_check_main", side_effect=only_newest):
            code, _, body = self.cli()
        self.assertEqual(code, 1)
        self.assertEqual([(f["stage"], f["reason"]) for f in body["failures"]],
                         [("check_latest_segment", "statistics.sums_match")])

    def test_a_disagreeing_check_or_a_failing_step_is_a_failure(self) -> None:
        make_zip(self.zips / "2099.zip", 大樂透=csv_text("L", 10))
        with mock.patch.object(owner_acceptance, "MIN_REPORT_PERIODS", 3), \
                mock.patch.object(owner_acceptance, "_feasibility",
                                  side_effect=KeyError("SECRET123")), \
                mock.patch.object(acceptance_checks, "cross_check_main",
                                  return_value={"sums_match": False}):
            code, printed, body = self.cli()
        self.assertEqual(code, 1)
        stages = {(f["stage"], f["reason"]) for f in body["failures"]}
        self.assertIn(("check", "statistics.sums_match"), stages)
        self.assertIn("feasibility", {f["stage"] for f in body["failures"]})
        self.assertNotIn("SECRET123", printed + json.dumps(body))

    def test_cross_check_notices_a_wrong_statistic(self) -> None:
        history = [Draw(f"999{i + 1:06d}", f"2000-01-{i + 1:02d}", tuple(numbers("P", i)[0]),
                        numbers("P", i)[1]) for i in range(20)]
        got = main_statistics(history, "P")
        self.assertEqual(set(acceptance_checks.cross_check_main(history, "P", got).values()), {True})
        wrong = dataclasses.replace(got, odd_counts=[got.odd_counts[0] + 1, *got.odd_counts[1:]],
                                    gaps={**got.gaps, 1: 999})
        found = acceptance_checks.cross_check_main(history, "P", wrong)
        self.assertEqual({k for k, ok in found.items() if not ok}, {"odd_even_match", "gaps_match"})

    def test_leakage_check_notices_tickets_that_change(self) -> None:
        history = tuple(Draw(f"999{i + 1:06d}", f"2000-01-{i + 1:02d}", tuple(numbers("L", i)[0]),
                             None) for i in range(12))
        calls: list[int] = []

        def changing(strategy: object, past: tuple, period: str) -> list:
            calls.append(1)
            return [Ticket(tuple(range(len(calls) % 5 + 1, len(calls) % 5 + 7)), None)]

        settings = {"game": "L", "m": 1, "seed": 1}
        with mock.patch.object(EngineStrategy, "__call__", changing):
            result = owner_acceptance.walk_forward("L", history, EngineStrategy(settings), warmup=8)
            found = acceptance_checks.leakage_and_repeat(history, "L", result, settings)
        self.assertEqual((found["passed"], found["different"] > 0), (False, True))

    def test_leakage_check_notices_a_walk_that_shows_the_judged_draw(self) -> None:
        history = tuple(Draw(f"999{i + 1:06d}", f"2000-01-{i + 1:02d}", tuple(numbers("L", i)[0]),
                             None) for i in range(20))
        settings = {"game": "L", "m": 5, "seed": 1}
        engine = EngineStrategy(settings)

        def leaky(past: tuple, period: str) -> list:   # an off-by-one: H(<=t)
            return engine(history[:len(past) + 1], period)

        honest = owner_acceptance.walk_forward("L", history, EngineStrategy(settings), warmup=12)
        leaked = owner_acceptance.walk_forward("L", history, leaky, warmup=12)
        self.assertTrue(acceptance_checks.leakage_and_repeat(history, "L", honest, settings)["passed"])
        found = acceptance_checks.leakage_and_repeat(history, "L", leaked, settings)
        self.assertEqual((found["passed"], found["different"] > 0), (False, True))

    def test_a_damaged_period_cell_never_reaches_the_report(self) -> None:
        marker = "SECRET-01-02-03-04-05-06"
        make_zip(self.zips / "2099.zip", 大樂透=csv_text("L", 10).replace("999000004", marker))
        code, printed, body = self.cli()
        self.assertEqual(code, 1)
        self.assertIn(("check", "health.unrecognised_period_rows"),
                      {(f["stage"], f["reason"]) for f in body["failures"]})
        health = body["games"]["L"]["health"]
        self.assertEqual((health["unrecognised_period_rows"], health["rows_by_year"]),
                         (1, {"999": 9}))
        self.assertNotIn("SEC", printed + json.dumps(body))

    def test_only_period_identifiers_are_listed_from_stored_data(self) -> None:
        """Data stored before the import rule, or edited since, is counted, not copied."""
        health = dict.fromkeys(
            ("status", "rows", "verified_rows", "single_source_rows", "owner_supplied_rows",
             "rights_fully_verified", "notes", "earliest", "latest", "unverified_boundaries",
             "calendar_version", "segments", "missing_extra"))
        health |= {"missing": ["999000002", "998: whole year", "SECRET"],
                   "quarantined_periods": ["SECRET", "999000003"],
                   "integrity_errors": ["SECRET-07"]}
        got = owner_acceptance._health(health, pd.Series(["999000001", "SECRET-07"]))
        self.assertNotIn("SECRET", json.dumps(got))
        self.assertEqual((got["missing_period_ids"], got["missing_periods"],
                          got["quarantined_period_ids"], got["integrity_error_ids"],
                          got["integrity_errors"], got["rows_by_year"],
                          got["unrecognised_period_rows"]),
                         (["999000002", "998: whole year"], 3, ["999000003"], [], 1,
                          {"999": 1}, 1))

    def test_ticket_ceilings_follow_spec_2(self) -> None:
        self.assertEqual([acceptance_checks.ticket_ceiling(g) for g in ("L", "P")], [8, 6])

    def test_short_backtest_is_not_reported(self) -> None:
        make_zip(self.zips / "2099.zip", 大樂透=csv_text("L", 60))
        with mock.patch.object(owner_acceptance, "walk_forward") as walk, \
                mock.patch.object(acceptance_checks, "RECENT_PERIODS", 1):
            code, _, body = self.cli()
        walk.assert_not_called()   # no hit is counted; feasibility only reads past draws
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

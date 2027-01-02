"""擁有者電腦核對指令（T-135、T-137、T-140、T-144、T-145）的參數與沒有資料（含只有表頭）時的
行為、純數學與結語判斷：不含任何開獎資料（D-089、D-090）。

分批與單次的比較、評級耗時量測、有資料的頁面期望值，以及「只有一個彩種有資料」的實際
執行，只能在擁有者電腦上以真實資料進行，這裡都沒有執行。
"""
from __future__ import annotations

import ast
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from streamlit import config

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))

import all_checks  # noqa: E402
import backtest_full  # noqa: E402
import expectation_check  # noqa: E402
import indicator_check  # noqa: E402
import long_run_check  # noqa: E402
import rating_timing  # noqa: E402
import real_data_checks  # noqa: E402
import research_check  # noqa: E402

from lotto_studio.backtest import features  # noqa: E402
from lotto_studio.data import draws  # noqa: E402
from lotto_studio.ui import local_data  # noqa: E402


# the command of deploy/owner_run.md for the fixed version, which has no --missing-game-only: it
# uses only TOOLS, GAMES and main, and checks its own temporary folder, which the fixed
# version only warns about; there the scripts folder is C:\ls3\app\scripts
FIXED_VERSION = (
    "import sys, pathlib, tempfile, os; "
    "sys.excepthook = lambda kind, *_: print('暫存檢查：中途出錯（' + kind.__name__ + '），以上不是通過'); "
    "sys.path.append(r'{scripts}'); import all_checks as a; "
    "d = pathlib.Path(sys.argv[-1], 'observations'); "
    "all((d / f'draws_{{g}}.csv').is_file() for g in a.GAMES) "
    "or sys.exit(print('缺彩種處理：未核對（資料目錄缺任一彩種的資料檔）') or 3); "
    "p = pathlib.Path(tempfile.mkdtemp(prefix='lotto-f-')); tempfile.tempdir = str(p); "
    "print('本次暫存資料夾：' + p.name, flush=True); a.TOOLS = (); rc = a.main(); "
    "left = os.listdir(p); left or p.rmdir(); "
    "print('暫存檢查：未清除，以上不是通過' if left else '暫存檢查：已清除'); "
    "sys.exit(rc or (4 if left else 0))")

def call(tool, *argv: str) -> tuple[int, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = tool.main(list(argv))
    return code, out.getvalue()


def header_only(folder: Path) -> None:
    """The empty state of both games: the header of the observation file and no row."""
    (folder / "observations").mkdir()
    for game in ("L", "P"):
        (folder / "observations" / f"draws_{game}.csv").write_bytes(
            (",".join(draws.CANONICAL) + "\n").encode())


def page_sentence(periods: int, each: float, pooled: float) -> str:
    """The sentence the statistics page writes, taken from its source; only figures go in."""
    source = (ROOT / "src/lotto_studio/ui/indicator_view.py").read_text("utf-8")
    node = next(n for n in ast.walk(ast.parse(source))
                if isinstance(n, ast.JoinedStr) and "單號期望" in ast.unparse(n))
    return eval(ast.unparse(node), {"draws": range(periods), "each": each, "pooled": pooled})


class OwnerScriptTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_bad_arguments(self) -> None:
        base = ["--data-dir", str(self.folder)]
        for tool, argv in ((long_run_check, []), (rating_timing, []), (all_checks, []),
                           (expectation_check, []), (expectation_check, [*base, "--x"]),
                           (long_run_check, [*base, "--batch", "0"]),
                           (long_run_check, [*base, "--periods", "7", "--batch", "7"]),
                           (long_run_check, [*base, "--strategy", "x"]),
                           (rating_timing, [*base, "--s13-periods", "-1"])):
            with self.subTest(tool=tool.__name__, argv=argv), self.assertRaises(SystemExit):
                call(tool, *argv)

    def test_no_data_is_told_and_nothing_is_written(self) -> None:
        for tool in (long_run_check, rating_timing):
            with self.subTest(tool=tool.__name__):
                code, said = call(tool, "--data-dir", str(self.folder))
                self.assertEqual(code, 3, said)
                self.assertEqual(said.count("沒有資料檔"), 2, said)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_all_checks_runs_every_tool_and_sums_up_no_data(self) -> None:
        code, said = call(all_checks, "--data-dir", str(self.folder))
        self.assertEqual(code, 3, said)
        for name, _, _ in all_checks.TOOLS:
            self.assertTrue((ROOT / "scripts" / f"{name}.py").is_file(), name)
            self.assertRegex(said, rf"(?m)^{name}[^\n]*：沒有資料（結束碼 3")
        self.assertIn(f"總結：{len(all_checks.TOOLS)} 項，通過 0 項；沒有資料", said)
        self.assertIn("缺彩種處理：未核對", said)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_header_only_files_are_no_data_to_every_reader(self) -> None:
        header_only(self.folder)
        base = ["--data-dir", str(self.folder)]
        for tool, extra in ((expectation_check, []), (research_check, []),
                            (backtest_full, ["--self-check", "1"]), (long_run_check, []),
                            (rating_timing, []), (indicator_check, [])):
            with self.subTest(tool=tool.__name__):
                code, said = call(tool, *base, *extra)
                self.assertEqual(code, 3, said)
                self.assertEqual(said.count("沒有已驗證的連續區段") + said.count("沒有資料檔"), 2,
                                 said)

    def test_the_timing_tools_read_through_the_shared_reader(self) -> None:
        """T-270: source only; a file with rows needs real draws."""
        for name in ("long_run_check", "rating_timing"):
            with self.subTest(tool=name):
                source = (ROOT / "scripts" / f"{name}.py").read_text("utf-8")
                self.assertEqual(source.count("found, _ = game_data(args.data_dir, game)"), 1)
                for own in ("read_bytes(", "segments(path)", "draws_{game}.csv"):
                    self.assertNotIn(own, source)

    def test_a_request_without_history_is_judged_in_full(self) -> None:
        """T-274: legal parameters and no draw; every part of judge() runs on the tickets."""
        for game in ("L", "P"):
            bad, info = Counter(), Counter()
            past = real_data_checks.Past([], real_data_checks.POOL[game])
            payload = {"game": game, "m": 5, "seed": 1, "history": []}
            with self.subTest(game=game):
                self.assertEqual(real_data_checks.judge(payload, past, bad, info), 5)
                self.assertEqual(+bad, Counter())
                self.assertLessEqual({"suspension_wrong", "illegal_ticket",
                                      "product_verifier_rejects"}, set(bad))

    def test_a_game_without_data_is_never_a_full_pass(self) -> None:
        for bad, stopped, finished, without, want in (
                (0, False, 4, [], 0), (0, False, 4, ["P"], 3), (1, False, 4, ["P"], 1),
                (0, True, 3, ["P"], 4), (0, False, 3, [], 4)):
            with self.subTest(bad=bad, stopped=stopped, finished=finished, without=without):
                line, code = research_check.verdict(finished, 4, bad, stopped, False, without)
                self.assertEqual(code, want, line)
                self.assertEqual("未全部核對（P 沒有資料）" in line, bool(without), line)
        for worst in (0, 1, 4):
            self.assertEqual(backtest_full.self_check_end(worst, []), ("", worst))
            line, code = backtest_full.self_check_end(worst, ["L"])
            self.assertEqual(code, worst or 3, line)
            self.assertIn("未全部核對（L 沒有資料）", line)

    def test_the_missing_game_check_reads_real_output(self) -> None:
        """Both games header only: the copy of one is run, and the tools name the kept game
        as missing too, which is not the handling asked for."""
        header_only(self.folder)
        work = self.folder / "work"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(all_checks.missing_game(self.folder, work, {}), 1, out.getvalue())
        said = out.getvalue()
        for name, _ in all_checks.ONE_GAME:
            self.assertRegex(said, rf"缺彩種 {name}: FAIL（結束碼 3")
        self.assertEqual(len(list((work / "one" / "observations").iterdir())), 1)
        self.assertEqual(all_checks.one_game("L", 0, []), 1)
        self.assertEqual(all_checks.one_game("L", 2, []), 4)

    def test_every_tool_is_also_run_with_one_game_only(self) -> None:
        self.assertEqual([name for name, _ in all_checks.ONE_GAME],
                         [name for name, _, _ in all_checks.TOOLS])

    def test_a_file_error_in_the_missing_game_check_is_told_without_paths(self) -> None:
        """No data file at all: looking at its size raises a real OSError (T-161)."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = all_checks.missing_game_or_unknown(self.folder, self.folder / "work", {})
        said = out.getvalue()
        self.assertEqual((code, said), (4, "缺彩種處理：無法判定（FileNotFoundError）\n"))

    def test_the_missing_game_entry_alone_never_passes_without_both_files(self) -> None:
        """An empty folder, then one header-only file: no tool of TOOLS and no copy is run."""
        for files in (0, 1):
            with self.subTest(files=files):
                if files:
                    header_only(self.folder)
                    (self.folder / "observations" / "draws_P.csv").unlink()
                with mock.patch.object(all_checks, "execute", side_effect=AssertionError):
                    code, said = call(all_checks, "--data-dir", str(self.folder),
                                      "--missing-game-only")
                self.assertEqual(code, 3, said)
                self.assertIn("缺彩種處理：未核對", said)
                self.assertIn("總結：1 項，通過 0 項；沒有資料", said)

    def test_the_missing_game_entry_alone_runs_only_the_one_game_tools(self) -> None:
        """Both files header only, so no draw is needed: every tool then names the kept game as
        missing too (FAIL). The real tools run; the temporary copy is gone afterwards."""
        header_only(self.folder)
        with tempfile.TemporaryDirectory() as scratch:
            with mock.patch.object(tempfile, "tempdir", scratch), \
                    mock.patch.object(all_checks, "run_tool", side_effect=AssertionError):
                code, said = call(all_checks, "--data-dir", str(self.folder),
                                  "--missing-game-only")
            self.assertEqual(os.listdir(scratch), [])
        self.assertEqual(code, 1, said)
        for name, _ in all_checks.ONE_GAME:
            self.assertRegex(said, rf"缺彩種 {name}: FAIL（結束碼 3")
        self.assertIn("總結：1 項，通過 0 項；有不符", said)
        self.assertNotIn(str(self.folder), said)

    def _line(self, scratch: str, before: str = "") -> tuple[int, str]:
        """The checklist's line in a new interpreter whose temporary folder is ``scratch``."""
        done = subprocess.run(
            [sys.executable, "-X", "utf8", "-I", "-B", "-c",
             before + FIXED_VERSION.format(scripts=ROOT / "scripts"),
             "--data-dir", str(self.folder)], capture_output=True,
            env={**os.environ, "TMPDIR": scratch, "TEMP": scratch, "TMP": scratch})
        return done.returncode, done.stdout.decode("utf-8")

    def test_the_command_for_the_fixed_version(self) -> None:
        # the line the owner copies is the line run below, with the fixed version's folder
        written = (ROOT / "deploy" / "owner_run.md").read_text("utf-8")
        self.assertIn(FIXED_VERSION.format(scripts=r"C:\ls3\app\scripts"), written)
        with tempfile.TemporaryDirectory() as scratch:
            code, said = self._line(scratch)
            self.assertEqual(code, 3, said)
            self.assertTrue(said.startswith("缺彩種處理：未核對"), said)
            header_only(self.folder)
            code, said = self._line(scratch)
            self.assertEqual(os.listdir(scratch), [])
        self.assertEqual(code, 1, said)
        for name, _ in all_checks.ONE_GAME:
            self.assertIn(f"缺彩種 {name}: ", said)
            self.assertNotRegex(said, rf"(?m)^{name}[ \w.-]*：")  # no part of TOOLS
        self.assertTrue(said.startswith("本次暫存資料夾：lotto-f-"), said)
        self.assertTrue(said.rstrip().endswith("暫存檢查：已清除"), said)

    def test_the_command_says_when_its_folder_is_left(self) -> None:
        """The removal is switched off and the one check is made to agree, so that only the
        folder decides: no draw row is needed."""
        header_only(self.folder)
        before = (f"import sys, tempfile; sys.path.append(r'{ROOT / 'scripts'}'); import all_checks; "
                  "all_checks.missing_game_or_unknown = lambda *_: 0; "
                  "import shutil; shutil.rmtree = lambda *_, **__: None; ")
        with tempfile.TemporaryDirectory() as scratch:
            code, said = self._line(scratch, before)
            mine, = Path(scratch).iterdir()
            self.assertTrue(any(mine.iterdir()))  # what is left is inside this run's own folder
        self.assertEqual(code, 4, said)
        self.assertIn(f"本次暫存資料夾：{mine.name}", said)
        self.assertIn("暫存資料夾未能刪除", said)
        self.assertTrue(said.rstrip().endswith("暫存檢查：未清除，以上不是通過"), said)
        self.assertNotIn(scratch, said)

    def test_a_folder_left_behind_is_never_a_pass(self) -> None:
        header_only(self.folder)
        # (what the only check answers, exit code): a disagreement still comes first
        for answer, code in ((0, 4), (1, 1), (4, 4), (KeyboardInterrupt, 4)):
            with self.subTest(answer=answer), tempfile.TemporaryDirectory() as scratch:
                stub = {"side_effect": answer} if answer is KeyboardInterrupt \
                    else {"return_value": answer}
                with mock.patch.object(tempfile, "tempdir", scratch), \
                        mock.patch.object(all_checks.shutil, "rmtree"), \
                        mock.patch.object(all_checks, "missing_game_or_unknown", **stub):
                    got, said = call(all_checks, "--data-dir", str(self.folder),
                                     "--missing-game-only")
                    mine, = Path(scratch).iterdir()
                self.assertEqual(got, code, said)
                self.assertIn(f"暫存資料夾未能刪除：系統暫存資料夾下的 {mine.name}", said)
                self.assertTrue(mine.name.startswith("lotto-check-"), mine.name)
                self.assertNotRegex(said, r"總結：[^\n]*；通過")
                self.assertNotIn(scratch, said)

    def test_an_unexpected_error_in_the_command_names_no_path(self) -> None:
        header_only(self.folder)
        before = (f"import sys; sys.path.append(r'{ROOT / 'scripts'}'); import all_checks; "
                  "all_checks.main = lambda: open('/no/such/place'); ")
        with tempfile.TemporaryDirectory() as scratch:
            code, said = self._line(scratch, before)
        self.assertEqual(code, 1, said)
        self.assertTrue(said.rstrip().endswith("暫存檢查：中途出錯（FileNotFoundError），以上不是通過"), said)
        self.assertNotIn("/no/such", said)
        # the removal that may raise on 3.12 must not come back
        self.assertNotIn("TemporaryDirectory(", (ROOT / "scripts" / "all_checks.py").read_text("utf-8"))

    def test_a_folder_that_cannot_be_looked_at_is_not_taken_as_removed(self) -> None:
        self.assertEqual(all_checks.leftover(self.folder / "gone"), "")
        self.assertEqual(all_checks.leftover(self.folder), "暫存資料夾未能刪除")
        # a name longer than a file system takes, and a path through a file: real errors other
        # than "no such folder"; Path.exists() answers False for the second one
        (self.folder / "file").write_bytes(b"")
        for path in (self.folder / ("x" * 300), self.folder / "file" / "under"):
            said = all_checks.leftover(path)
            self.assertTrue(said.startswith("無法確認暫存資料夾是否已刪除（"), said)
            self.assertNotIn(str(self.folder), said)

    def test_the_direct_sums_are_the_two_figures_of_the_product(self) -> None:
        for game in ("L", "P"):
            for periods in (2, 3, 20, 500, 3000, 6000):
                with self.subTest(game=game, periods=periods):
                    each, pooled = expectation_check.direct(game, periods)
                    self.assertAlmostEqual(each, features.number_mean_gap(game, periods), places=8)
                    self.assertAlmostEqual(pooled, features.window_mean_gap(game, periods),
                                           places=8)

    def test_each_figure_is_read_under_its_own_name(self) -> None:
        each, pooled = expectation_check.direct("L", 50)
        said = [page_sentence(1500, each, pooled)]
        self.assertTrue(expectation_check.agrees(said, 1500, each, pooled), said)
        for periods, first, second in ((1499, each, pooled), (1500, pooled, each),
                                       (1500, each + 0.02, pooled)):
            self.assertFalse(expectation_check.agrees(said, periods, first, second))
        self.assertFalse(expectation_check.agrees([], 1500, each, pooled))

    def test_the_page_can_be_run_as_the_check_runs_it(self) -> None:
        header_only(self.folder)
        address = config.get_option("server.address")
        self.addCleanup(config.set_option, "server.address", address)
        config.set_option("server.address", "localhost")
        with mock.patch.dict(os.environ, {local_data.ENV_VAR: str(self.folder)}):
            shown = expectation_check.captions("P", 0)
        self.assertTrue(shown)
        self.assertFalse([c for c in shown if expectation_check.SHOWN.search(c)])


if __name__ == "__main__":
    unittest.main()

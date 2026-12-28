"""擁有者電腦核對指令（T-135、T-137、T-140）的參數與沒有資料時的行為：不含任何開獎資料
（D-089、D-090）。

分批與單次的比較、評級耗時量測只能在擁有者電腦上以真實資料執行，這裡都沒有執行。
"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))

import all_checks  # noqa: E402
import long_run_check  # noqa: E402
import rating_timing  # noqa: E402


def call(tool, *argv: str) -> tuple[int, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = tool.main(list(argv))
    return code, out.getvalue()


class OwnerScriptTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_bad_arguments(self) -> None:
        base = ["--data-dir", str(self.folder)]
        for tool, argv in ((long_run_check, []), (rating_timing, []), (all_checks, []),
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
        self.assertEqual(list(self.folder.iterdir()), [])


if __name__ == "__main__":
    unittest.main()

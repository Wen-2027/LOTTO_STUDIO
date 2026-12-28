"""The real data check can stop and go on: state file, time limit and damaged state (T-83).

Run over an empty history, so no draw is made up; what it computes on a history is only
ever checked on the Owner's computer.
"""
from __future__ import annotations

import contextlib
import io
import itertools
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))

import numpy as np  # noqa: E402
import research_check  # noqa: E402

from lotto_studio.backtest import condition_ratio  # noqa: E402


def work(slow=False):
    return [(f"L:{name}", f"L {name}", job, after and f"L:{after}")
            for name, job, after in research_check.items("L", [[]], slow)]


def run(state, minutes=None):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        found = research_check.run(work(), state, minutes)
    return found, out.getvalue(), err.getvalue()


class ResumeTest(unittest.TestCase):
    def test_s13_is_extra_items_of_a_slow_run_only(self) -> None:
        quick = [name for name, _, _ in research_check.items("L", [[]], slow=False)]
        slow = research_check.items("L", [[]], slow=True)
        self.assertEqual([name for name, _, _ in slow], quick + ["S13 1/1"])
        self.assertEqual(research_check.S13_BLOCK, 100)

    def test_s13_runs_over_an_empty_history_and_keeps_its_totals(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ok, carry = research_check.check_s13("L", [[]], 0, None)
        self.assertTrue(ok)
        self.assertEqual((carry["wrong"], carry["running"]["triggers"]), (0, 0))
        self.assertIn("L S13: PASS", out.getvalue())

    def test_adding_a_period_is_checked_and_timed_over_an_empty_history(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertTrue(research_check.check_conditions("P", [[]]))
        line = out.getvalue().splitlines()[-1]
        self.assertTrue(line.startswith("P 條件增量（不含 S13）: PASS  不符組數=0  固定占比"), line)
        self.assertIn("全量耗時=", line)

    def test_a_test_fed_in_two_blocks_equals_one_pass_over_every_outcome(self) -> None:
        """Nine periods whose pi are the nine exact fixed shares, every pass/fail sequence,
        cut at every place; no draw involved. Equal to the last bit, not to some decimals."""
        shares = condition_ratio.fixed_shares("L", condition_ratio.request_for("L"))
        pi = np.array([shares[cid] for cid in condition_ratio.FIXED])
        for outcomes in itertools.product((0, 1), repeat=len(pi)):
            passed = np.array(outcomes)
            whole = condition_ratio.Running("S02").add(
                "L", condition_ratio.Series(passed, pi)).kept()
            for cut in range(len(pi) + 1):
                first = condition_ratio.Running("S02").add(
                    "L", condition_ratio.Series(passed[:cut], pi[:cut]))
                kept = json.loads(json.dumps(first.kept()))
                second = condition_ratio.Running("S02", kept).add(
                    "L", condition_ratio.Series(passed[cut:], pi[cut:]))
                self.assertEqual(second.kept(), whole, (outcomes, cut))

    def test_a_second_run_repeats_the_figures_without_working_them_out(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / "state.json"
            (finished, bad, stopped), first, told = run(state)
            self.assertEqual((finished, bad, stopped), (len(work()), 0, False))
            self.assertNotIn("沿用", told)
            again, second, told = run(state)
            self.assertEqual((again, second), ((finished, 0, False), first))
            self.assertEqual(told.count("沿用"), finished)

    def test_no_item_starts_after_the_time_is_up_and_a_later_run_goes_on(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / "state.json"
            found, out, _ = run(state, minutes=0)
            self.assertEqual((found, out), ((0, 0, True), ""))
            self.assertFalse(state.exists())
            self.assertEqual(run(state)[0], (len(work()), 0, False))
            self.assertEqual(run(state, minutes=0)[0], (len(work()), 0, False))  # all kept

    def test_a_cut_off_state_file_or_other_code_counts_as_nothing_done(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / "state.json"
            run(state)
            code = research_check.code_digest()
            self.assertEqual(len(research_check.load_state(state, code)), len(work()))
            self.assertEqual(research_check.load_state(state, code[::-1]), {})
            state.write_bytes(state.read_bytes()[:-40])
            self.assertEqual(research_check.load_state(state, code), {})
            self.assertNotIn("沿用", run(state)[2])


class StateFileRefusalTest(unittest.TestCase):
    """--state is never written over anything but this tool's own state file (T-147). The
    foreign file is a copy of a real file of this repository; the data folder holds none."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name) / "data"
        self.data.mkdir()
        self.outside = Path(folder.name) / "outside"
        self.outside.mkdir()
        self.foreign = (ROOT / "README.md").read_bytes()

    def main(self, state: Path) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = research_check.main(["--data-dir", str(self.data), "--state", str(state)])
        return code, out.getvalue()

    def test_another_file_is_refused_and_keeps_its_bytes(self) -> None:
        for target in (self.outside / "notes.md", self.data / "notes.md"):
            with self.subTest(target=target.parent.name):
                target.write_bytes(self.foreign)
                code, said = self.main(target)
                self.assertEqual((code, target.read_bytes()), (2, self.foreign), said)
                self.assertIn("拒絕執行", said)

    def test_the_data_and_program_folders_and_a_folder_are_refused(self) -> None:
        new = self.data / "state.json"
        for target in (new, ROOT / "README.md", self.outside):
            with self.subTest(target=target.name):
                code, said = self.main(target)
                self.assertEqual(code, 2, said)
        self.assertFalse(new.exists())
        self.assertEqual((ROOT / "README.md").read_bytes(), self.foreign)

    def test_a_new_name_and_an_own_state_file_go_on(self) -> None:
        state = self.outside / "state.json"
        self.assertEqual(self.main(state)[0], 3)  # no data: not refused
        spare = self.outside / "state.json.new"
        spare.write_bytes(self.foreign)
        run(state)
        written = state.read_bytes()
        self.assertEqual(self.main(state)[0], 3)
        self.assertEqual((state.read_bytes(), spare.read_bytes()), (written, self.foreign))
        state.write_bytes(written[:-40])  # no longer a whole state file
        self.assertEqual(self.main(state)[0], 2)
        self.assertEqual(state.read_bytes(), written[:-40])


if __name__ == "__main__":
    unittest.main()

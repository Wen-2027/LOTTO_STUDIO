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
        """All pass/fail sequences of five periods, cut at every place; no draw involved."""
        share = condition_ratio.fixed_shares("L", condition_ratio.request_for("L"))["S02"]
        for outcomes in itertools.product((0, 1), repeat=5):
            passed, pi = np.array(outcomes), np.full(5, share)
            whole = condition_ratio.assess("L", "S02", [condition_ratio.Series(passed, pi)])
            for cut in range(6):
                first = condition_ratio.Running("S02").add(
                    "L", condition_ratio.Series(passed[:cut], pi[:cut]))
                kept = json.loads(json.dumps(first.kept()))
                found = condition_ratio.Running("S02", kept).add(
                    "L", condition_ratio.Series(passed[cut:], pi[cut:])).finding()
                self.assertEqual((found.triggers, found.rating), (whole.triggers, whole.rating))
                for name in ("success", "retention_base", "peak_log_m"):
                    self.assertAlmostEqual(getattr(found, name), getattr(whole, name), 12)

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


if __name__ == "__main__":
    unittest.main()

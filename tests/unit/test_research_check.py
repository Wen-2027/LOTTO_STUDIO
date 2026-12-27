"""The real data check can stop and go on: state file, time limit and damaged state (T-83).

Run over an empty history, so no draw is made up; what it computes on a history is only
ever checked on the Owner's computer.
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

import research_check  # noqa: E402

from lotto_studio.domain.conditions import CONDITION_IDS  # noqa: E402


def work():
    return [(f"L:{name}", f"L {name}", job)
            for name, job in research_check.items("L", [[]], slow=False)]


def run(state, minutes=None):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        found = research_check.run(work(), state, minutes)
    return found, out.getvalue(), err.getvalue()


class ResumeTest(unittest.TestCase):
    def test_s13_is_an_item_of_its_own_and_only_of_a_slow_run(self) -> None:
        quick = [name for name, _ in research_check.items("L", [[]], slow=False)]
        slow = [name for name, _ in research_check.items("L", [[]], slow=True)]
        self.assertEqual(slow, quick + ["S13"])
        self.assertEqual({c for c in CONDITION_IDS if c != "S13"}, set(quick) & set(CONDITION_IDS))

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

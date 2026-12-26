"""One-key run: the report's names against the product's own sources (D-089).

No fake NAS, SSH, store, token or report is made up.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "deploy" / "nas"))

import install  # noqa: E402
import owner_report  # noqa: E402

from lotto_studio.data import bundle, fetch  # noqa: E402


class ReportTest(unittest.TestCase):
    def test_every_problem_of_the_daily_page_has_a_name(self) -> None:
        source = (ROOT / "src/lotto_studio/data/daily.py").read_text("utf-8")
        ends = set(re.findall(r'(?:log\(data_dir, |status = |return )"([a-z_]+)"', source))
        ends |= set(re.findall(r'else "([a-z_]+)"', source)) - {"ok"}
        ends = {end for end in ends if end not in ("ok", "resumed", "idle")}
        self.assertLessEqual({"stopped", "failed", "not_updated", "started", "unreadable"}, ends)
        codes = [f"daily_{end}" for end in ends] + [
            f"daily_skipped_{g}_{why}" for g in "LP" for why in bundle.SKIPPED] + [
            f"daily_mismatch_{g}" for g in "LP"]
        self.assertEqual([c for c in codes if c not in owner_report.PROBLEMS], [])
        self.assertLessEqual(ends - {"unreadable"}, set(owner_report.DAILY))  # log entries
        self.assertEqual(set(owner_report.SITES), set(install.SITES))
        self.assertEqual(set(owner_report.SITES), fetch.ALLOWED_HOSTS)

    def test_values_are_written_anew(self) -> None:
        """Only the empty report; no time or value is typed in."""
        self.assertEqual(owner_report.text({}).splitlines()[0], "結果 ? ?")


if __name__ == "__main__":
    unittest.main()

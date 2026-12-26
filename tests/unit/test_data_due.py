"""Due and overdue draws: constants and the empty state at the real time (D-089).

No page, run, refusal, log or clock reading is made up.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts", "deploy/nas"):
    sys.path.insert(0, str(ROOT / extra))

import nas_run  # noqa: E402
import owner_acceptance  # noqa: E402

from lotto_studio.data import due, layout, routine, update  # noqa: E402


class OfficialLayoutTest(unittest.TestCase):
    def test_single_source_matches_the_acceptance_tool(self) -> None:
        self.assertEqual(layout.LAYOUT, owner_acceptance.LAYOUT)
        self.assertEqual(layout.DATE_FORMAT, owner_acceptance.DATE_FORMAT)
        plan = update.official_plan()
        self.assertEqual(set(plan), {"L", "P"})
        plan["L"].mapping["extra"] = "changed"
        self.assertNotEqual(layout.LAYOUT["L"][1]["extra"], "changed")


class FixedScheduleTest(unittest.TestCase):
    def test_the_setting_does_not_verify_any_date(self) -> None:
        self.assertEqual(nas_run.DRAW_TIME, routine.DRAW_TIME)


class EmptyDataTest(unittest.TestCase):
    def test_no_data_is_reported_as_no_data_now(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = due.report(Path(tmp), datetime.now(due.TAIPEI), nas_run.DRAW_TIME, 4.0)
        for game in ("L", "P"):
            with self.subTest(game=game):
                self.assertIn("NO_DATA", out[game]["status"])


if __name__ == "__main__":
    unittest.main()

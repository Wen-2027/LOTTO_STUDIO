"""Did the latest draws arrive? The state without any log, at the real time (D-089).

Log lines, run records and clock readings are not made up; the checks that needed them are
preserved, not run, under the pending register.
"""
from __future__ import annotations

import unittest
from datetime import datetime

import test_ui_local_data as fixtures
from lotto_studio.data import due, routine, runs
from lotto_studio.ui.health_view import ATTEMPT_TEXT

NEVER = {g: routine.Exceptions() for g in ("L", "P")}


class RunStateTest(fixtures.Base):
    def test_no_log_yet(self) -> None:
        run = runs.read_run(self.root)
        self.assertEqual(run, runs.RunState())
        self.assertEqual(runs.from_json(runs.to_json(run)), run)
        for data in (None, [], {}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                runs.from_json(data)

    def test_every_logged_status_has_a_text(self) -> None:
        self.assertEqual(set(ATTEMPT_TEXT), runs.WORDS)


class DueTest(unittest.TestCase):
    def test_nothing_listed_and_the_next_update_is_ahead(self) -> None:
        now = datetime.now(due.TAIPEI)
        self.assertFalse(due.run_missing([], None, now))
        self.assertGreater(due.next_due(now, NEVER), now)


if __name__ == "__main__":
    unittest.main()

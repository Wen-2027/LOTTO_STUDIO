"""Did the latest draws arrive? The run record and the schedule (T-57, T-81).

No draw record is built (D-086), so the overview on the health page is not tested here; dates
below are days of the calendar.
"""
from __future__ import annotations

import json
import unittest
from datetime import datetime
from pathlib import Path

import test_ui_local_data as fixtures
from lotto_studio.data import due, routine, runs
from lotto_studio.ui.health_view import ATTEMPT_TEXT

NEVER = {g: routine.Exceptions() for g in ("L", "P")}


def tpe(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=due.TAIPEI)


def log(root: Path, *entries: tuple[str, str]) -> None:
    (root / "update_log.jsonl").write_text("".join(
        json.dumps({"at": at, "status": status, "detail": "secret detail"}) + "\n"
        for at, status in entries), "utf-8")


class RunStateTest(fixtures.Base):
    def test_last_attempt_and_last_success(self) -> None:
        self.assertEqual(runs.read_run(self.root), runs.RunState())
        log(self.root, ("2001-01-02T00:00:00Z", "ok"), ("2001-01-03T00:00:00Z", "failed"))
        (self.root / routine.EXCEPTIONS_FILE).write_text(
            '{"L": {"added": ["2001-01-06"]}}', "utf-8")
        run = runs.read_run(self.root)
        self.assertEqual((run.attempt_at, run.attempt, run.download_at, run.success_at),
                         ("2001-01-03T00:00:00Z", "failed", *["2001-01-02T00:00:00Z"] * 2))
        self.assertEqual(runs.from_json(json.loads(json.dumps(runs.to_json(run)))), run)
        self.assertNotIn("secret", json.dumps(runs.to_json(run)))

    def test_a_damaged_log_or_hand_entry_is_never_taken_for_success(self) -> None:
        log(self.root, ("2001-01-02T00:00:00Z", "ok"))
        with (self.root / "update_log.jsonl").open("a", encoding="utf-8") as out:
            out.write("{half a li")
        (self.root / routine.EXCEPTIONS_FILE).write_text("[", "utf-8")
        run = runs.read_run(self.root)
        self.assertEqual((run.attempt_at, run.attempt, run.changes), ("", "unreadable", NEVER))
        log(self.root, ("yesterday", "ok"), )
        self.assertEqual(runs.read_run(self.root).attempt, "unreadable")

    def test_strict_reading_of_a_bundle_record(self) -> None:
        good = runs.to_json(runs.RunState("2001-01-02T00:00:00Z", "ok"))
        for change in ({"attempt": "great"}, {"attempt": 1}, {"attempt_at": "today"},
                       {"success_at": None}, {"download_at": 0}, {"changes": []}, {"changes": {"X": {}}},
                       {"changes": {"L": {"added": ["2001-13-01"]}}}, {"extra": 1}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                runs.from_json(good | change)
        for data in (None, [], {}, "ok"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                runs.from_json(data)

    def test_every_logged_status_has_a_text(self) -> None:
        self.assertEqual(set(ATTEMPT_TEXT), runs.WORDS)


class DueTest(unittest.TestCase):
    def test_next_update(self) -> None:
        # Friday 2026-12-25: L is drawn that evening, P on Monday
        now = tpe("2026-12-25T21:00")
        self.assertEqual(due.next_due(now, NEVER, ("L",)), tpe("2026-12-26T00:30"))
        self.assertEqual(due.next_due(now, NEVER, ("P",)), tpe("2026-12-29T00:30"))
        self.assertEqual(due.next_due(now, NEVER), tpe("2026-12-26T00:30"))
        moved = {"P": routine.Exceptions(added=frozenset({tpe("2026-12-27T00:00").date()}))}
        self.assertEqual(due.next_due(now, moved, ("P",)), tpe("2026-12-28T00:30"))

    def test_a_missing_run_is_told_from_a_run_in_progress(self) -> None:
        day = [tpe("2026-12-25T00:00").date()]  # due 12-26 00:30
        for now, attempt, missing in (
                ("2026-12-26T00:29", None, False), ("2026-12-26T02:29", None, False),
                ("2026-12-26T02:30", None, True), ("2026-12-26T02:30", "2026-12-26T00:31", False),
                ("2026-12-26T02:30", "2026-12-25T23:00", True),
                ("2026-12-27T01:00", "2026-12-26T00:31", False),
                ("2026-12-27T02:30", "2026-12-26T00:31", True)):
            with self.subTest(now=now, attempt=attempt):
                self.assertEqual(due.run_missing(day, attempt and tpe(attempt), tpe(now)), missing)
        self.assertFalse(due.run_missing([], None, tpe("2026-12-26T12:00")))


if __name__ == "__main__":
    unittest.main()

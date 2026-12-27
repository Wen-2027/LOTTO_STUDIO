"""L-A00 8121516002, 8121775972: an older draw is never passed off as the previous one.
The calendar, the real clock and request keys only; no draw, date or record is made up."""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.data import due, routine, runs  # noqa: E402
from lotto_studio.data.schedule import CALENDARS  # noqa: E402
from lotto_studio.domain.models import RequestError, parse_request  # noqa: E402
from lotto_studio.ui import local_data  # noqa: E402
from lotto_studio.ui.panel import previous_basis  # noqa: E402


def held_days(game: str) -> list[str]:
    """Draw days of the last weeks whose draw time has passed, newest first."""
    now, none = datetime.now(due.TAIPEI), routine.Exceptions()
    return [day.isoformat() for day in (now.date() - timedelta(n) for n in range(30))
            if routine.expects_draw(game, CALENDARS[game], day, none)
            and due.due_at(day, routine.DRAW_TIME, 0) <= now]


class PreviousBasisTest(unittest.TestCase):
    def setUp(self) -> None:
        self.days = held_days("L")

    def test_the_newest_daily_draw_stands_when_nothing_later_was_held(self) -> None:
        newest, earlier, end = self.days[0], self.days[2], self.days[4]
        self.assertEqual(previous_basis(end, newest, ()), "daily")
        # draws missing between the history and the daily one do not matter for it
        self.assertEqual(previous_basis(end, newest, (earlier,)), "daily")

    def test_no_older_draw_is_passed_off(self) -> None:
        newest, before, end = self.days[0], self.days[1], self.days[4]
        self.assertEqual(previous_basis(end, None, (newest,)), "none")
        self.assertEqual(previous_basis(end, before, (newest,)), "none")

    def test_an_unknown_state_is_not_taken_as_nothing_missing(self) -> None:
        self.assertEqual(previous_basis(self.days[0], None, None), "none")
        self.assertEqual(previous_basis(self.days[1], self.days[0], None), "none")

    def test_the_end_of_the_history_stands_when_nothing_is_missing(self) -> None:
        self.assertEqual(previous_basis(self.days[0], None, ()), "history")

    def test_a_draw_counts_as_held_from_its_draw_time_not_from_the_download(self) -> None:
        for game in CALENDARS:
            with self.subTest(game=game), tempfile.TemporaryDirectory() as empty:
                facts = local_data._update_facts((), (), game, runs.read_run(pathlib.Path(empty)))
                self.assertEqual(facts["drawn"][-1], held_days(game)[0])
                self.assertLessEqual(set(facts["overdue"]), set(facts["drawn"]))


class PreviousFromTest(unittest.TestCase):
    def test_only_the_two_stated_forms_are_accepted(self) -> None:
        for value, previous in (("daily", None), ("other", None), (["none"], None)):
            with self.subTest(value=value), self.assertRaises(RequestError):
                parse_request({"game": "L", "m": 1, "previous_draw": previous,
                               "previous_from": value})

    def test_stating_none_leaves_no_previous_draw(self) -> None:
        request = parse_request({"game": "L", "m": 1, "previous_from": "none"})
        self.assertEqual((request.previous_main, request.previous_source), (None, None))


if __name__ == "__main__":
    unittest.main()

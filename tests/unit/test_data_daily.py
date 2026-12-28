"""Daily result page: the parts that need no page, row or log (D-089).

Product constants and the NAS scheduler's own next run from the real clock.
"""
from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "deploy/nas"):
    sys.path.insert(0, str(ROOT / extra))

import nas_run  # noqa: E402

from lotto_studio.data import daily, due, githubstore, publish, quality, routine  # noqa: E402
from lotto_studio.data.schedule import CALENDARS  # noqa: E402


class ReleaseTest(unittest.TestCase):
    def test_sent_encrypted_in_its_own_file_but_not_published(self) -> None:
        source = quality.SOURCES[daily.SOURCE_ID]
        self.assertTrue(source.download_confirmed)
        self.assertFalse(source.redistribution_confirmed)
        self.assertNotIn(daily.SOURCE_ID, publish.CLOUD_TRANSFER_ALLOWED)
        self.assertEqual(publish.DAILY_TRANSFER_ALLOWED, {daily.SOURCE_ID})


class ReadWindowTest(unittest.TestCase):
    """The calendar and the real clock only: no draw row, page or log."""

    def test_a_draw_stays_on_the_page_until_the_next_one_of_its_game_is_held(self) -> None:
        now, none = datetime.now(due.TAIPEI), routine.Exceptions()
        today = now.date()
        for game, calendar in CALENDARS.items():
            held = [day for day in (today - timedelta(n) for n in range(30))
                    if routine.expects_draw(game, calendar, day, none)
                    and due.due_at(day, routine.DRAW_TIME, 0) <= now]
            self.assertTrue(daily.on_page(game, held[0], now, none, routine.DRAW_TIME))
            self.assertFalse(daily.on_page(game, held[1], now, none, routine.DRAW_TIME))


class CommandTest(unittest.TestCase):
    def test_a_read_by_hand_still_needs_the_audited_code(self) -> None:
        with self.assertRaisesRegex(ValueError, "LOTTO_CODE_SHA"):
            nas_run.main(["--daily"])

    def test_a_wake_with_nothing_to_read_still_sends_what_is_unsent(self) -> None:
        # Real commands on an empty directory. Without a token publishing fails before any
        # request, and the state it leaves shows that it was tried.
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {
                "LOTTO_DATA_DIR": tmp, "LOTTO_CODE_SHA": "0" * 40,
                "LOTTO_CODE_DIGEST": nas_run.code_digest(ROOT),
                "LOTTO_STUDIO_BUNDLE_REPO": githubstore.CODE_REPO,
                "LOTTO_STUDIO_BUNDLE_WRITE_TOKEN": "", "LOTTO_STUDIO_DEPLOY_REPO": ""}):
            run = partial(subprocess.run, capture_output=True)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(nas_run.run_daily(os.environ, ROOT, run), 1)
            self.assertEqual((Path(tmp) / "publish_state.json").read_text("utf-8"),
                             '{"ok": false}')

    def test_the_times_are_shared_and_avoid_the_reserved_hour(self) -> None:
        self.assertEqual(nas_run.READ_HOURS, daily.READ_HOURS)
        # the next scheduled update, from the real clock and the shipped settings
        due_time = nas_run.next_run(datetime.now(nas_run.TAIPEI), nas_run.DRAW_TIME, 4)
        times = [due_time + timedelta(hours=h) for h in daily.READ_HOURS]
        self.assertTrue(all(b - a >= daily.MIN_WAIT for a, b in zip(times, times[1:])))
        for moment in times:
            minute = moment.hour * 60 + moment.minute
            self.assertFalse(19 * 60 + 15 <= minute <= 20 * 60 + 15)
            self.assertLess(moment - due_time, due.FRESH)


if __name__ == "__main__":
    unittest.main()

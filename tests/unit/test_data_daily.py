"""Daily result page: the parts that need no page, row or log (D-089).

Product constants and the NAS scheduler's own next run from the real clock.
"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "deploy/nas"):
    sys.path.insert(0, str(ROOT / extra))

import nas_run  # noqa: E402

from lotto_studio.data import daily, due, publish, quality  # noqa: E402


class ReleaseTest(unittest.TestCase):
    def test_sent_encrypted_in_its_own_file_but_not_published(self) -> None:
        source = quality.SOURCES[daily.SOURCE_ID]
        self.assertTrue(source.download_confirmed)
        self.assertFalse(source.redistribution_confirmed)
        self.assertNotIn(daily.SOURCE_ID, publish.CLOUD_TRANSFER_ALLOWED)
        self.assertEqual(publish.DAILY_TRANSFER_ALLOWED, {daily.SOURCE_ID})


class CommandTest(unittest.TestCase):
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

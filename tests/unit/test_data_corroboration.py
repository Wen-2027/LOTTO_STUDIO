"""D-052 year-boundary anchors. No draw record is built (D-086).

Joining years by data consistency needs rows of draws, so it has no automated test.
"""
from __future__ import annotations

import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.data import schedule  # noqa: E402


class AnchorTest(unittest.TestCase):
    def test_anchors_are_on_the_rule_weekdays(self) -> None:
        for period, day, url in schedule.CORROBORATION["P"].anchors:
            with self.subTest(period=period):
                first = date(day.year, 1, 1)
                on = [first + timedelta(n) for n in range((day - first).days + 1)]
                self.assertIn(day.weekday(), (0, 3))
                self.assertEqual(day.year, int(period[:3]) + 1911)
                self.assertEqual(sum(d.weekday() in (0, 3) for d in on), int(period[3:]))
                self.assertTrue(url.startswith(schedule.BASE_URL))
        self.assertEqual(set(schedule.CORROBORATION), {"P"})


if __name__ == "__main__":
    unittest.main()

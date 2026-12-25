"""Data health page (T-55).

Every input is the ABSTRACT TEST VALUE of test_ui_local_data: none of it is a draw
record; files exist only in temporary directories.
"""
from __future__ import annotations

import unittest
from unittest import mock

import pandas as pd

import test_ui_local_data as fixtures
from test_ui_stats_page import PageBase
from lotto_studio.data import draws, quality
from lotto_studio.ui import local_data
from lotto_studio.ui.health_view import DATASET_NAME, LICENCE_URL, PROVIDER
from lotto_studio.ui.texts import NOT_ENABLED


def with_conflict() -> pd.DataFrame:
    """1..9 without 4, and a second, different observation of period 7."""
    other = fixtures.abstract_frame([7])
    other.loc[0, "m1"] = 1
    other["content_sha256"] = draws._row_hashes(other)
    return pd.concat([fixtures.abstract_frame([1, 2, 3, 5, 6, 7, 8, 9]), other])


class HealthLoaderTest(fixtures.Base):
    def test_report_fields(self) -> None:
        fixtures.write(self.root, with_conflict())
        before = fixtures.snapshot(self.root)
        health = local_data.load_health(str(self.root), "L")
        self.assertEqual(fixtures.snapshot(self.root), before)
        self.assertEqual(health.problem, "")
        self.assertEqual((health.rows, health.verified_rows, health.single_source_rows), (7, 7, 7))
        self.assertEqual(health.missing, ("999000004", "999000007"))
        self.assertEqual(health.quarantined_periods, ("999000007",))
        self.assertEqual([s["rows"] for s in health.segments], [3, 2, 2])
        self.assertEqual(health.sources, (("abstract-test", 9),))
        self.assertFalse(health.dataset_72921)
        self.assertEqual(health.years, (999,))
        for flag in ("STALE", "GAP", "GAP_UNVERIFIED", "CONFLICT"):
            self.assertIn(flag, health.status)

    def test_report_without_any_verified_segment(self) -> None:
        fixtures.write(self.root, fixtures.abstract_frame([1, 2], source="abstract-unregistered"))
        health = local_data.load_health(str(self.root), "L")
        self.assertEqual((health.problem, health.segments, health.verified_rows), ("", (), 0))
        self.assertIn("BLOCKED", health.status)

    def test_report_when_everything_is_quarantined(self) -> None:
        other = fixtures.abstract_frame([1])
        other.loc[0, "m1"] = 1
        other["content_sha256"] = draws._row_hashes(other)
        fixtures.write(self.root, pd.concat([fixtures.abstract_frame([1]), other]))
        health = local_data.load_health(str(self.root), "L")
        self.assertEqual((health.problem, health.rows, health.latest), ("", 0, ""))
        self.assertEqual(health.quarantined_periods, ("999000001",))

    def test_problems_carry_nothing_else(self) -> None:
        fixtures.write(self.root, b"broken")
        health = local_data.load_health(str(self.root), "L")
        self.assertIn("壞檔", health.problem)
        self.assertEqual(health, local_data.Health(problem=health.problem))
        self.assertNotIn(str(self.root), health.problem)


class HealthPageTest(PageBase):
    def test_status_gaps_conflicts_and_segments(self) -> None:
        fixtures.write(self.root, with_conflict())
        app = self.open("資料健康")
        text = [m.value for m in app.markdown]
        self.assertTrue(any(x.startswith("**狀態：") and "CONFLICT" in x for x in text))
        self.assertIn("**缺期：2 筆**", text)
        self.assertIn("**隔離的衝突期別（不納入可用集合）：1 筆**", text)
        self.assertIn("**已驗證連續區段：3 段**", text)
        tables = [t.value for t in app.table]
        self.assertTrue(any(list(t.columns) == ["缺少的期別"] and len(t) == 2 for t in tables))
        # a table cell would cut the 64 characters off without a sign
        digest = local_data.load_health(str(self.root), "L").digest
        self.assertTrue(next(c for c in app.code if c.value == digest).proto.wrap_lines)
        self.assertFalse(any(digest in t.to_string() for t in tables))
        # a source outside dataset 72921 gets neither its attribution nor its licence
        self.assertFalse(any(PROVIDER in x for x in text))

        app.radio(key="w_health_game").set_value("P").run()
        self.assert_clean(app)
        self.assertTrue(any("缺少 observations/draws_P.csv" in w.value for w in app.warning))
        self.assertEqual(len(app.table), 2)  # the overview of the other game only

    def test_attribution_for_dataset_72921(self) -> None:
        source_id = "tlc:72921-linked-zip:owner_supplied"  # label only; the rows are abstract
        fixtures.write(self.root, fixtures.abstract_frame([1, 2], source=source_id))
        app = self.open("資料健康")
        text = "\n".join(m.value for m in app.markdown)
        for part in (PROVIDER, DATASET_NAME, LICENCE_URL, "年份（民國）：999"):
            self.assertIn(part, text)
        captions = [c.value for c in app.caption]
        self.assertIn(quality.CLAIMED_ORIGIN_NOTE, captions)
        self.assertIn(quality.RIGHTS_NOTE, captions)

    def test_no_figures_without_usable_data(self) -> None:
        fixtures.write(self.root, b"broken")
        for configured, address in ((False, "localhost"), (True, "localhost"), (True, "0.0.0.0")):
            with self.subTest(configured=configured, address=address), \
                    mock.patch.object(local_data, "_guarded",
                                      wraps=local_data._guarded) as read:
                app = self.open("資料健康", configured, address)
                self.assertEqual(len(app.table), 0)
                self.assertTrue(any(i.value.startswith(NOT_ENABLED) for i in app.info))
                if not configured or address == "0.0.0.0":
                    read.assert_not_called()


if __name__ == "__main__":
    unittest.main()

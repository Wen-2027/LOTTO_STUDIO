"""Batched long back-test (T-83): the bounds, the identity and the states. No draw is made up.

A period is judged here by nothing but its index in the range, so only the bookkeeping is
seen. That the batched walk of real periods equals one walk, and the assessment and tables
of a finished run, need real data and are not tested here.
"""
from __future__ import annotations

import hashlib
import secrets
import sys
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.backtest import resumable  # noqa: E402
from lotto_studio.domain.models import history_hash  # noqa: E402

NO_DRAWS = history_hash(())


def settings() -> dict:
    return {"game": "L", "m": 1, "mode": "auto_relax", "h4_disjoint": True,
            "seed": secrets.randbits(32)}


def new_run(game: str = "L", total: int = 7, warmup: int = 0, fixed: dict | None = None,
            data: str = NO_DRAWS) -> resumable.LongRun:
    return resumable.LongRun(game, "engine", fixed or settings(), warmup, warmup + total, data,
                             ("", ""))


def index(t: int) -> tuple[list, dict]:
    return [t], {}


class BatchTest(unittest.TestCase):
    def test_batches_cover_the_range_once_and_in_order(self) -> None:
        warmup, total = secrets.randbelow(50), 20 + secrets.randbelow(20)
        for limit in (1, 3, total, total + 5):
            with self.subTest(limit=limit):
                run, told, sizes = new_run(total=total, warmup=warmup), [], []
                while not run.complete:
                    before = run.done
                    resumable.run_batch(run, index, limit, 3600, told.append)
                    sizes.append(run.done - before)
                self.assertEqual(run.periods, list(range(warmup, warmup + total)))
                self.assertEqual(told, list(range(1, total + 1)))  # kept before told
                self.assertTrue(all(0 < size <= limit for size in sizes))
                resumable.run_batch(run, self.fail, limit, 3600)  # nothing left to judge

    def test_a_batch_out_of_time_keeps_its_finished_period(self) -> None:
        run = new_run()
        resumable.run_batch(run, index, 30, -1)
        self.assertEqual((run.done, run.complete), (1, False))
        resumable.run_batch(run, index, 30, -1)
        self.assertEqual(run.periods, [0, 1])

    def test_a_period_reached_twice_is_kept_once(self) -> None:
        """A newer script of the session judges the same period while this one still does."""
        run = new_run(total=5)

        def overtaken(t: int) -> tuple[list, dict]:
            resumable.run_batch(run, index, 1, 3600)
            return index(t)

        resumable.run_batch(run, overtaken, 3, 3600)
        self.assertEqual(run.periods, [0, 1, 2])

    def test_nothing_to_assess_before_the_range_is_complete(self) -> None:
        run = new_run(total=3)
        for _ in range(3):
            with self.assertRaises(ValueError):
                run.backtest()
            resumable.run_batch(run, index, 1, 3600)
        result = run.backtest()
        self.assertEqual((result.periods, result.history_hash, result.warmup, result.game),
                         ([0, 1, 2], NO_DRAWS, 0, "L"))

    def test_a_range_must_hold_a_period(self) -> None:
        for total, warmup in ((0, 0), (1, -1)):
            with self.subTest(total=total, warmup=warmup), self.assertRaises(ValueError):
                new_run(total=total, warmup=warmup)


class IdentityTest(unittest.TestCase):
    def test_every_input_and_the_code_are_part_of_it(self) -> None:
        fixed = settings()
        base = ["L", "engine", fixed, 2, 9, NO_DRAWS]
        same = resumable.run_identity(*base)
        self.assertEqual(resumable.run_identity(*base[:2], dict(fixed), *base[3:]), same)
        other_data = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
        for place, value in ((0, "P"), (1, "random"), (2, {**fixed, "seed": fixed["seed"] ^ 1}),
                             (2, {**fixed, "m": 2}), (3, 3), (4, 10), (5, other_data)):
            with self.subTest(place=place):
                changed = [*base[:place], value, *base[place + 1:]]
                self.assertNotEqual(resumable.run_identity(*changed), same)
        with mock.patch.object(resumable, "code_digest", return_value=other_data):
            self.assertNotEqual(resumable.run_identity(*base), same)

    def test_a_partial_run_goes_when_anything_changed(self) -> None:
        run, other = new_run(), new_run("P")
        runs = {"L": run, "P": other}
        for identity in (run.identity, None):
            self.assertIsNone(resumable.review(runs, "L", identity, NO_DRAWS))
            self.assertIs(runs["L"], run)
        self.assertIs(resumable.review(runs, "L", new_run().identity, NO_DRAWS), run)
        self.assertEqual(runs, {"P": other})  # the other game's run is not touched
        self.assertIsNone(resumable.review(runs, "L", None, NO_DRAWS))
        newer = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
        self.assertIs(resumable.review(runs, "P", None, newer), other)
        self.assertEqual(runs, {})

    def test_a_finished_run_stays_until_the_data_changes(self) -> None:
        run = new_run(total=1)
        resumable.run_batch(run, index, 1, 3600)
        runs = {"L": run}
        self.assertIsNone(resumable.review(runs, "L", new_run().identity, NO_DRAWS))
        self.assertIs(runs["L"], run)
        newer = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
        self.assertIsNone(resumable.review(runs, "L", run.identity, newer))  # not "partial"
        self.assertEqual(runs, {})


def show_partial(total: int) -> None:  # the script of an AppTest: imports stay inside
    from lotto_studio.backtest import resumable
    from lotto_studio.domain.models import history_hash
    from lotto_studio.ui import backtest_view

    run = resumable.LongRun("L", "engine", {"seed": 1}, 0, total, history_hash(()), ("", ""))
    resumable.run_batch(run, lambda t: ([t], {}), 2, 3600)
    backtest_view._long_state(run, run.identity)
    backtest_view._long_state(None, None)


class UnfinishedPageTest(unittest.TestCase):
    def test_only_progress_is_shown(self) -> None:
        app = AppTest.from_function(show_partial, args=(5,), default_timeout=60).run()
        self.assertEqual([e.value for e in app.exception], [])
        self.assertEqual((len(app.table), len(app.code), len(app.warning), len(app.error),
                          len(app.markdown)), (0, 0, 0, 0, 0))
        self.assertEqual([i.value for i in app.info],
                         ["整段期間尚未完成；完成前不顯示命中數與檢定。按「執行一批」接續。",
                          "尚未開始。選好期間後按「執行一批」才會計算。"])

def show_locked(total: int) -> None:  # the script of an AppTest: imports stay inside
    import streamlit as st

    from lotto_studio.backtest import resumable
    from lotto_studio.domain.models import history_hash
    from lotto_studio.ui import app, backtest_view

    app.keep_widget_values()  # as the page frame does before every page
    runs = st.session_state.setdefault(backtest_view.LONG_RUNS, {})
    if "made" not in st.session_state:
        settings = {"game": "L", "m": 1, "mode": "auto_relax", "h4_disjoint": True, "seed": 7}
        run = resumable.LongRun("L", "engine", settings, 0, total, history_hash(()), ("", ""))
        resumable.run_batch(run, lambda t: ([t], {}), 2, 3600)
        runs["L"], st.session_state["made"] = run, True
    data = st.session_state["data"] if "data" in st.session_state else history_hash(())
    current = backtest_view._unfinished("L", data)
    if current is not None:  # no period labels and no draws: a batch has nothing to walk
        backtest_view._locked([""] * total, (), current, *st.columns(2))


class LockedSettingsTest(unittest.TestCase):
    """An unfinished long run (T-94). Starting one needs draws and is not tested."""

    def open(self) -> AppTest:
        app = AppTest.from_function(show_locked, args=(5,), default_timeout=60).run()
        self.assert_clean(app)
        return app

    def assert_clean(self, app: AppTest) -> None:
        self.assertEqual([e.value for e in app.exception], [])

    def press(self, app: AppTest, key: str) -> None:
        app.button(key=key).click().run()
        self.assert_clean(app)

    def done(self, app: AppTest) -> int | None:
        runs = app.session_state["backtest_batch"]
        return runs["L"].done if "L" in runs else None

    def test_no_setting_can_be_changed_and_the_fixed_ones_are_listed(self) -> None:
        app = self.open()
        self.assertEqual((len(app.radio), len(app.selectbox), len(app.number_input)), (0, 0, 0))
        self.assertEqual([b.key for b in app.button], ["bt_batch", "bt_discard"])
        fixed = app.table[0].value
        self.assertEqual(dict(zip(fixed["項目"], fixed["值"]))["亂數種子"], "7")

    def test_progress_goes_only_after_a_confirmation(self) -> None:
        app = self.open()
        self.press(app, "bt_discard")
        self.assertEqual(self.done(app), 2)
        self.assertEqual([b.key for b in app.button],
                         ["bt_batch", "bt_discard_yes", "bt_discard_no"])
        self.assertIn("2／5", app.warning[0].value)
        self.press(app, "bt_discard_no")
        self.assertEqual((self.done(app), len(app.warning)), (2, 0))
        self.press(app, "bt_discard")
        self.press(app, "bt_discard_yes")
        self.assertEqual((self.done(app), len(app.button)), (None, 0))

    def test_a_batch_the_walk_refuses_does_not_keep_the_lock(self) -> None:
        app = self.open()
        self.press(app, "bt_batch")
        self.assertEqual((self.done(app), len(app.button), len(app.error)), (None, 0, 1))

    def test_other_data_or_code_ends_the_lock(self) -> None:
        other = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
        app = self.open()
        app.session_state["data"] = other  # the history now has another hash
        app.run()
        self.assert_clean(app)
        self.assertEqual((self.done(app), len(app.button), len(app.warning)), (None, 0, 1))
        app = self.open()
        with mock.patch.object(resumable, "code_digest", return_value=other):
            app.run()
        self.assert_clean(app)
        self.assertEqual((self.done(app), len(app.button)), (None, 0))


if __name__ == "__main__":
    unittest.main()

"""Did the latest draws arrive? The top of the health page (T-57, T-81).

Every input is the ABSTRACT TEST VALUE of test_ui_local_data: period year 999, dates
in 2001 and formula-made numbers. None of it is a draw record; the clock is patched.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import test_ui_local_data as fixtures
from test_data_github_store import ALLOWED, RepositoryBase
from test_ui_attribution import DIRECT, rows
from test_ui_remote_data import decrypted
from test_ui_stats_page import PageBase
from lotto_studio.data import due, quality, routine, runs
from lotto_studio.ui import local_data, remote
from lotto_studio.ui.health_view import ATTEMPT_TEXT

import data_cli  # noqa: E402  (test_data_github_store put scripts on the path)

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


class OverviewBase:
    """Made-up rows end on 2001-03-02 (seq 60), a Friday; the next routine draws are
    P on Monday 03-05 and L on Tuesday 03-06."""

    def clock(self, text: str) -> None:
        patch = mock.patch.object(local_data, "_now", lambda: tpe(text))
        patch.start()
        self.addCleanup(patch.stop)

    def shown(self, app) -> tuple[dict[str, tuple[str, ...]], dict[str, str]]:
        self.assert_clean(app)
        draws_table, state = app.table[0].value, app.table[1].value
        return ({r["項目"]: (r["大樂透"], r["威力彩"]) for _, r in draws_table.iterrows()},
                dict(zip(state["更新狀態"], state["內容"])))


def write_daily(root: Path, **seqs: int) -> None:
    """One made-up row of the daily page per game."""
    (root / "daily").mkdir(exist_ok=True)
    for game, seq in seqs.items():
        fixtures.abstract_frame([seq], game, source="ctbc:result-page").to_csv(
            root / "daily" / f"draws_{game}.csv", index=False)


class LocalOverviewTest(OverviewBase, PageBase):
    def setUp(self) -> None:
        super().setUp()
        for game in ("L", "P"):
            fixtures.write(self.root, rows(DIRECT, 60, game), game)

    def test_latest_draws_counts_and_times(self) -> None:
        self.clock("2001-03-03T12:00")
        log(self.root, ("2001-03-02T16:31:00Z", "ok"))
        app = self.open("資料健康")
        table, state = self.shown(app)
        for column, game in enumerate(("L", "P")):
            row = rows(DIRECT, 60, game).iloc[-1]
            self.assertEqual(table["最新期別"][column], row["period"])
            self.assertEqual(table["開獎日期"][column].replace("\\", ""), "2001-03-02")
            self.assertEqual(table["開獎號碼"][column],
                             " ".join(f"{int(row[f'm{k}']):02d}" for k in range(1, 7)))
            self.assertEqual(table["特別號／第二區"][column], f"{int(row['extra']):02d}")
            self.assertEqual(table["累計入庫期數"][column], "60")
        self.assertEqual(table["下次預定更新"], ("2001-03-07 00:30", "2001-03-06 00:30"))
        self.assertEqual(state, {"NAS：最近下載嘗試": "2001-03-03 00:31", "NAS：嘗試結果": "成功",
                                 "NAS：最近成功下載": "2001-03-03 00:31",
                                 "NAS：最近全部通過驗證": "2001-03-03 00:31"})
        self.assertEqual(table["資料是否過期"], ("未過期", "未過期"))
        stored = rows(DIRECT, 60, "L").iloc[-1]["retrieved_at"]  # the draw's own, not the run's
        self.assertEqual(table["成功入庫時間（以來源檔取得時間計）"][0][:10], stored[:10])
        self.assertTrue(app.success[0].value.startswith("資料正常"))
        self.assertEqual(len(app.error), 0)

    def test_each_failure_is_named_and_the_last_good_draw_stays(self) -> None:
        self.clock("2001-03-06T12:00")  # P of 03-05 is overdue since 00:30
        before, today = "2001-03-02 00:31", "2001-03-06 00:31"
        cases = ((("2001-03-05T16:31:00Z", "failed"), "下載失敗", before),
                 (("2001-03-05T16:31:00Z", "denied"), "來源拒絕", before),
                 (("2001-03-05T16:31:00Z", "partial"), "驗證失敗", today),
                 (("2001-03-02T16:31:00Z", "ok"), "未執行更新", "2001-03-03 00:31"))
        for entry, text, downloaded in cases:
            with self.subTest(entry=entry):
                log(self.root, ("2001-03-01T16:31:00Z", "ok"), entry)
                app = self.open("資料健康")
                table, state = self.shown(app)
                self.assertEqual(len(app.error), 1)
                self.assertEqual(state["NAS：最近成功下載"], downloaded)
                self.assertEqual(table["資料是否過期"], ("未過期", "過期 1 期"))
                self.assertIn(text, app.error[0].value)
                self.assertTrue(any("威力彩有 1 期" in w.value for w in app.warning))
                self.assertEqual(len(app.success), 0)
                self.assertEqual(table["最新期別"][1], rows(DIRECT, 60, "P").iloc[-1]["period"])
                self.assertNotIn("secret detail", "".join(e.value for e in app.error))

    def test_not_published_yet_becomes_overdue_and_is_never_normal(self) -> None:
        log(self.root, ("2001-03-05T16:31:00Z", "ok"))  # it ran, the draw was not there yet
        self.clock("2001-03-06T12:00")
        app = self.open("資料健康")
        self.assertEqual((len(app.error), len(app.success)), (0, 0))
        self.assertIn("下載成功，但其中沒有", app.warning[-1].value)
        self.clock("2001-03-07T01:00")  # more than a day late; the 00:30 run may still work
        app = self.open("資料健康")
        self.assertTrue(any("威力彩" in e.value and "資料過期" in e.value for e in app.error))

    def test_an_old_gap_is_never_normal(self) -> None:
        """Too old for the overdue check, which looks back 35 days."""
        self.clock("2001-03-03T12:00")
        log(self.root, ("2001-03-02T16:31:00Z", "ok"))
        full = rows(DIRECT, 60, "L")
        fixtures.write(self.root, full[full["period"] != "999000010"], "L")
        health = local_data.load_health(str(self.root), "L")
        self.assertEqual((health.missing, health.overdue), (("999000010",), ()))
        app = self.open("資料健康")
        self.assertEqual([e.value.split("，")[0] for e in app.error], ["驗證失敗：大樂透有缺期"])
        self.assertEqual(len(app.success), 0)

    def test_a_daily_draw_is_shown_as_unconfirmed(self) -> None:
        """L follows the yearly rows, P leaves a gap."""
        self.clock("2001-03-05T12:00")
        write_daily(self.root, L=61, P=62)
        table, _ = self.shown(self.open("資料健康"))
        self.assertEqual(table["每日來源最新期別（待年度檔核對）"], ("999000061", "999000062"))
        self.assertEqual(table["最新期別"], ("999000061", "999000060"))
        self.assertEqual([text[:3] for text in table["每日來源是否納入統計與回測"]], ["已納入", "未納入"])
        self.assertEqual(table["累計入庫期數"], ("61", "60"))

    def test_a_contradicted_daily_draw_is_named_and_not_used(self) -> None:
        self.clock("2001-03-03T12:00")
        (self.root / "daily").mkdir()
        fixtures.abstract_frame([60], start=fixtures.START + timedelta(days=1),
                                source="ctbc:result-page").to_csv(
            self.root / "daily" / "draws_L.csv", index=False)
        app = self.open("資料健康")
        table, _ = self.shown(app)
        self.assertEqual([e.value.split("：")[0] for e in app.error], ["來源不符"])
        self.assertIn("999000060", app.error[0].value)
        self.assertEqual((table["最新期別"][0], table["累計入庫期數"][0]), ("999000060", "60"))
        self.assertNotIn("每日來源號碼", table)

    def test_one_unreadable_game_is_not_normal(self) -> None:
        self.clock("2001-03-03T12:00")
        fixtures.write(self.root, b"broken", "P")
        app = self.open("資料健康")
        self.assertTrue(any("威力彩未載入" in e.value for e in app.error))
        self.assertEqual(len(app.success), 0)

    def test_status_prints_the_hash_the_page_shows(self) -> None:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            data_cli.main(["--data-dir", str(self.root), "status"])
        printed = json.loads(output.getvalue())["observations_sha256"]
        for game in ("L", "P"):
            content = (self.root / "observations" / f"draws_{game}.csv").read_bytes()
            self.assertEqual(printed[game], hashlib.sha256(content).hexdigest())
            self.assertEqual(printed[game], local_data.load_health(str(self.root), game).digest)


class RemoteOverviewTest(OverviewBase, RepositoryBase):
    def test_a_failed_update_still_reaches_the_app(self) -> None:
        self.clock("2001-03-06T12:00")
        with ALLOWED:
            log(self.root, ("2001-03-02T16:31:00Z", "ok"))
            self.assertEqual(self.cli()[0], 0)
            log(self.root, ("2001-03-02T16:31:00Z", "ok"), ("2001-03-05T16:31:00Z", "failed"))
            self.assertEqual(self.cli()[0], 0)  # same rows, new outcome: sent
            self.assertIn('"unchanged": 1', self.cli()[1])
        self.assertEqual(self.puts(), 2)
        app = self.remote("資料健康", decrypted(self.fake.file))
        table, state = self.shown(app)
        self.assertIn("下載失敗", app.error[0].value)
        self.assertEqual(state["NAS：最近成功下載"], "2001-03-03 00:31")
        self.assertEqual((state["雲端：讀取狀態（瀏覽器回報）"], state["雲端：同步是否過期"]), ("成功", "未過期"))
        self.assertEqual(table["累計入庫期數"], ("60", "60"))

    def test_the_app_shows_daily_draws_as_the_local_page_does(self) -> None:
        self.clock("2001-03-05T12:00")
        write_daily(self.root, L=61, P=62)  # L continues the yearly rows, P does not
        with ALLOWED:
            log(self.root, ("2001-03-04T16:31:00Z", "ok"))
            self.assertEqual(self.cli()[0], 0)
        message = decrypted(self.fake.file)
        table, _ = self.shown(self.remote("資料健康", message))
        self.assertEqual(table["每日來源最新期別（待年度檔核對）"], ("999000061", "999000062"))
        self.assertEqual([text[:3] for text in table["每日來源是否納入統計與回測"]], ["已納入", "未納入"])
        self.assertEqual((table["最新期別"], table["累計入庫期數"]),
                         (("999000061", "999000060"), ("61", "60")))
        with self.session() as state:
            remote.receive(message)
            for game, last in (("L", "999000061"), ("P", "999000060")):
                there, here = local_data.current(game), local_data.load(str(self.root), game)
                self.assertEqual((there, there.last_period), (here, last))
            self.assertIn("待年度檔核對", str(local_data.current("L").notes))
            self.assertIn("remote_held", state)
            off = {"ctbc:result-page": quality.Source(True, True)}
            with mock.patch.dict(quality.SOURCES, off):
                self.assertEqual(local_data.current("L").last_period, "999000060")
                self.assertEqual(local_data.current_health("L").daily_draw, {})

    def test_a_daily_file_left_out_is_named_and_the_rest_stays(self) -> None:
        self.clock("2001-03-03T12:00")
        write_daily(self.root, L=61, P=61)
        path = self.root / "daily" / "draws_L.csv"
        path.write_bytes(path.read_bytes().replace(b"999000061", b"999000062"))  # not its hash
        with ALLOWED:
            log(self.root, ("2001-03-02T16:31:00Z", "ok"))
            self.assertEqual(self.cli()[0], 0)
        app = self.remote("資料健康", decrypted(self.fake.file))
        table, _ = self.shown(app)
        self.assertEqual([e.value.split("，")[0] for e in app.error],
                         ["每日來源未採用：大樂透的每日資料檔損壞或內容不符格式"])
        self.assertEqual(table["累計入庫期數"], ("60", "61"))
        self.assertEqual(len(app.success), 0)
        here = local_data.load_health(str(self.root), "L")
        self.assertEqual((here.daily_skipped, here.rows, here.problem), ("unreadable", 60, ""))

    def test_nothing_arrived_is_not_blamed_on_one_side(self) -> None:
        self.clock("2001-03-06T12:00")
        with ALLOWED:
            log(self.root, ("2001-03-02T16:31:00Z", "ok"))
            self.assertEqual(self.cli()[0], 0)
        app = self.remote("資料健康", decrypted(self.fake.file))
        self.assertIn("雲端無法分辨", app.error[0].value)
        table, state = self.shown(app)
        self.assertEqual((state["雲端：同步是否過期"], table["資料是否過期"]),
                         ("過期", ("未過期", "過期 1 期")))

    def test_the_last_good_data_stay_while_the_service_is_down(self) -> None:
        self.clock("2001-03-03T12:00")
        with ALLOWED:
            log(self.root, ("2001-03-02T16:31:00Z", "ok"))
            self.assertEqual(self.cli()[0], 0)
        good = decrypted(self.fake.file)
        self.assertTrue(self.remote("資料健康", good).success)
        app = self.remote("資料健康", good | {"late": 11})
        table, state = self.shown(app)
        self.assertIn("同步失敗", app.error[0].value)
        self.assertIn("11 分鐘前", app.error[0].value)
        self.assertIn("沿用", state["雲端：讀取狀態（瀏覽器回報）"])
        self.assertEqual(table["累計入庫期數"], ("60", "60"))
        self.assertEqual(len(app.success), 0)
        stats = self.remote("歷史統計", good | {"late": 11})
        self.assertTrue(any("同步失敗" in c.value for c in stats.caption))


if __name__ == "__main__":
    unittest.main()

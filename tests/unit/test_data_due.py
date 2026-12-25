"""Official layout in ``update``, due draws and bounded retries (T-74).

Every row and calendar here is MADE UP for the test (ROC years 998/999).
"""
from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts", "deploy/nas"):
    sys.path.insert(0, str(ROOT / extra))

import data_cli  # noqa: E402
import nas_run  # noqa: E402
import owner_acceptance  # noqa: E402

from lotto_studio.data import due, fetch, index, layout, update  # noqa: E402
from lotto_studio.data.schedule import DrawCalendar, ScheduleRule  # noqa: E402

BASE = f"https://{fetch.CDN_HOST}/app/FilesForDownload/Download/LottoResult/"


def at(day: str, clock: str = "12:00") -> datetime:
    return datetime.fromisoformat(f"{day}T{clock}:00+08:00")


def quiet(*argv: str) -> tuple[int, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = data_cli.main(list(argv))
    return code, out.getvalue()


def official_zip(year: str, *days: str) -> bytes:
    """Made-up rows under the official headers."""
    columns = layout.LAYOUT["L"][1]
    lines = [",".join(columns.values())]
    for seq, day in enumerate(days, 1):
        cells = {"period": f"{year}{seq:06d}", "draw_date": day.replace("-", "/"),
                 "extra": "7", **{f"m{i}": str(i) for i in range(1, 7)}}
        lines.append(",".join(cells[name] for name in columns))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(f"大樂透_{year}.csv", "\ufeff" + "\n".join(lines) + "\n")
    return buffer.getvalue()


class Site:
    """Stands in for the fetcher; no network."""

    def __init__(self, files: dict[str, bytes], error: Exception | None = None) -> None:
        self.files, self.error, self.min_interval = files, error, 0.0

    def get(self, url: str) -> bytes:
        if url == fetch.PLATFORM_INDEX_URL:
            return json.dumps([dict.fromkeys(index.COLUMNS, "x") | {
                "資料所屬年度": year, "下載連結": f"{BASE}2{year}.zip"}
                for year in ("998", "999")]).encode()
        if self.error:
            raise self.error
        return b"" if url.endswith("robots.txt") else self.files[url[-7:-4]]


class OfficialLayoutTest(unittest.TestCase):
    def test_single_source_matches_the_acceptance_tool(self) -> None:
        self.assertEqual(layout.LAYOUT, owner_acceptance.LAYOUT)
        self.assertEqual(layout.DATE_FORMAT, owner_acceptance.DATE_FORMAT)
        plan = update.official_plan()
        self.assertEqual(set(plan), {"L", "P"})
        plan["L"].mapping["extra"] = "changed"
        self.assertNotEqual(layout.LAYOUT["L"][1]["extra"], "changed")

    def test_update_imports_without_a_plan_file(self) -> None:
        site = Site({"998": official_zip("998", "2000-01-03"),
                     "999": official_zip("999", "2000-01-10", "2000-01-17")})
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(data_cli, "Fetcher", return_value=site):
            code, out = quiet("--data-dir", tmp, "update")
            self.assertEqual(code, 0, out)
            summary = json.loads(out)
            self.assertEqual(summary["import"]["imported"], ["999:L", "998:L"])
            self.assertEqual(summary["import"]["no_member"], ["999:P", "998:P"])
            self.assertEqual(due.stored_dates(Path(tmp), "L"),
                             [date(2000, 1, 3), date(2000, 1, 10), date(2000, 1, 17)])

    def test_rate_limit_is_not_retried(self) -> None:
        for status, code, logged in ((429, 2, "rate_limited"), (503, 1, "failed")):
            site = Site({}, fetch.FetchError(f"HTTP {status}", status))
            with self.subTest(status=status), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.object(data_cli, "Fetcher", return_value=site):
                self.assertEqual(quiet("--data-dir", tmp, "update")[0], code)
                entry = json.loads((Path(tmp) / "update_log.jsonl").read_text("utf-8"))
                self.assertEqual(entry["status"], logged)


def mondays(**kwargs: object) -> DrawCalendar:
    """Abstract calendar, not a real schedule."""
    rule = ScheduleRule(date(2000, 1, 1), date(2000, 1, 31), frozenset({0}),
                        "abstract-test", date(2000, 1, 1))
    return DrawCalendar("abstract", (rule,), **kwargs)  # type: ignore[arg-type]


class OverdueTest(unittest.TestCase):
    def check(self, stored: list[date], now: datetime, calendar: DrawCalendar | None = None,
              **kwargs: object) -> due.Due:
        return due.overdue(calendar or mondays(), stored, now, "20:30", 4.0, **kwargs)

    def test_due_only_after_draw_time_plus_delay(self) -> None:
        stored = [date(2000, 1, 3)]
        before = self.check(stored, at("2000-01-11", "00:29"))
        self.assertEqual((before.overdue, before.status), ((), ["OK"]))
        after = self.check(stored, at("2000-01-11", "00:30"))
        self.assertEqual((after.overdue, after.status, after.fresh),
                         ((date(2000, 1, 10),), ["STALE"], True))
        utc = at("2000-01-11", "00:30").astimezone(due.timezone.utc)
        self.assertEqual(self.check(stored, utc).overdue, after.overdue)

    def test_older_misses_are_listed_but_not_fresh(self) -> None:
        result = self.check([date(2000, 1, 3)], at("2000-01-27"))
        self.assertEqual(result.overdue,
                         (date(2000, 1, 10), date(2000, 1, 17), date(2000, 1, 24)))
        self.assertFalse(result.fresh)

    def test_inner_miss_added_and_cancelled_days(self) -> None:
        calendar = mondays(added=frozenset({date(2000, 1, 12)}),
                           cancelled=frozenset({date(2000, 1, 17)}))
        result = self.check([date(2000, 1, 3), date(2000, 1, 24)], at("2000-01-27"), calendar)
        self.assertEqual(result.overdue, (date(2000, 1, 10), date(2000, 1, 12)))

    def test_old_data_is_checked_from_its_last_row(self) -> None:
        result = self.check([date(2000, 1, 3)], at("2000-01-27"), lookback_days=2)
        self.assertEqual(result.first_checked, date(2000, 1, 4))
        self.assertEqual(len(result.overdue), 3)

    def test_unverified_days_are_reported_not_guessed(self) -> None:
        result = self.check([date(2000, 1, 31)], at("2000-02-10"))
        self.assertEqual((result.overdue, result.status), ((), ["SCHEDULE_UNVERIFIED"]))
        self.assertEqual(result.unverified[0], date(2000, 2, 1))

    def test_no_data_and_bad_settings(self) -> None:
        result = self.check([], at("2000-01-11"), lookback_days=8)
        self.assertEqual((result.overdue, result.status),
                         ((date(2000, 1, 3), date(2000, 1, 10)), ["NO_DATA", "STALE"]))
        for draw_time, delay, now in (("", 4, at("2000-01-11")), ("20:30", 24, at("2000-01-11")),
                                      ("20:30", 4, datetime(2000, 1, 11))):
            with self.subTest(draw_time=draw_time, delay=delay), self.assertRaises(ValueError):
                due.overdue(mondays(), [], now, draw_time, delay)

    def test_report_uses_the_registered_calendars(self) -> None:
        # Wednesday; the registered calendar has a Tuesday (Lotto) and Monday (Super) draw.
        with tempfile.TemporaryDirectory() as tmp:
            out = due.report(Path(tmp), at("2020-01-08", "10:00"), "20:30", 4.0)
        self.assertEqual(out["L"]["overdue"][-1], "2020-01-07")
        self.assertTrue(out["L"]["retry_useful"])
        self.assertEqual(out["P"]["overdue"][-1], "2020-01-06")
        self.assertFalse(out["P"]["retry_useful"])
        with tempfile.TemporaryDirectory() as tmp:
            out = due.report(Path(tmp), at("2025-01-08"), "20:30", 4.0)
        self.assertEqual(out["P"]["status"], ["NO_DATA", "SCHEDULE_UNVERIFIED"])
        self.assertEqual(out["P"]["overdue"], [])

    def test_cli_exit_code(self) -> None:
        for useful, expected in ((True, 3), (False, 0)):
            with mock.patch.object(due, "report", return_value={"L": {"retry_useful": useful}}), \
                    tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(quiet("--data-dir", tmp, "due", "--draw-time", "20:30")[0],
                                 expected)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(quiet("--data-dir", tmp, "due", "--draw-time", "x")[0], 1)


class RetryTest(unittest.TestCase):
    def schedule(self, updates: list[object], due_codes: list[int], start: str = "00:30",
                 **settings: str) -> tuple[int, int, list[float]]:
        env = {"LOTTO_CODE_SHA": "a" * 40, "LOTTO_CODE_DIGEST": nas_run.code_digest(ROOT),
               "LOTTO_DRAW_TIME": "20:30", "LOTTO_DATA_DIR": "/abstract", **settings}
        now, sleeps, count = [at("2000-01-11", start)], [], {"update": 0, "due": 0}

        def run(command: list[str], timeout: float) -> SimpleNamespace:
            name = command[6]
            if name == "snapshot":
                return SimpleNamespace(returncode=0)
            plan = updates if name == "update" else due_codes
            value = plan[min(count[name], len(plan) - 1)]
            count[name] += 1
            if isinstance(value, Exception):
                raise value
            return SimpleNamespace(returncode=value)

        def sleep(seconds: float) -> None:
            sleeps.append(seconds)
            now[0] += timedelta(seconds=seconds)

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = nas_run.run_scheduled(env, ROOT, run, sleep, lambda: now[0])
        return code, count["update"], sleeps

    def test_bounded_retries_while_a_due_draw_is_missing(self) -> None:
        self.assertEqual(self.schedule([0], [3]), (0, 4, [3600.0] * 3))
        self.assertEqual(self.schedule([1, 0], [3, 0]), (0, 2, [3600.0]))
        self.assertEqual(self.schedule([0], [0]), (0, 1, []))
        self.assertEqual(self.schedule([1], [1]), (1, 1, []))  # cannot tell: no retry
        self.assertEqual(self.schedule([0], [3], LOTTO_RETRY_MAX="0"), (0, 1, []))

    def test_refusal_is_never_retried(self) -> None:
        self.assertEqual(self.schedule([2], [3]), (2, 1, []))
        self.assertEqual(self.schedule([1, 2], [3]), (2, 2, [3600.0]))

    def test_timeout_counts_as_a_failure(self) -> None:
        expired = subprocess.TimeoutExpired("x", 1)
        self.assertEqual(self.schedule([expired, 0], [3, 0]), (0, 2, [3600.0]))

    def test_stops_before_the_next_scheduled_run(self) -> None:
        # 23:00 start, next schedule 00:30: one 60-minute retry would not fit a 30-minute run.
        self.assertEqual(self.schedule([1], [3], start="23:00"), (1, 1, []))
        code, attempts, sleeps = self.schedule([1], [3], LOTTO_RETRY_MAX="6",
                                               LOTTO_RETRY_MINUTES="600")
        self.assertEqual((attempts, sleeps), (3, [36000.0, 36000.0]))

    def test_settings_have_hard_limits(self) -> None:
        for settings in ({"LOTTO_RETRY_MAX": "7"}, {"LOTTO_RETRY_MAX": "-1"},
                         {"LOTTO_RETRY_MINUTES": "1"}, {"LOTTO_RETRY_MINUTES": "nan"},
                         {"LOTTO_DRAW_TIME": ""}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                self.schedule([0], [0], **settings)


if __name__ == "__main__":
    unittest.main()

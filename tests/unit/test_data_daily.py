"""The daily result page (T-31): conditions of use, checks, independence, display.

The page is MADE UP: same outer structure as the real one, but Minguo year 89 (2000,
before either game existed), periods from 1 and the numbers 1 to 6. No draw record.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts", "deploy/nas"):
    sys.path.insert(0, str(ROOT / extra))

import pandas as pd  # noqa: E402

import data_cli  # noqa: E402
import nas_run  # noqa: E402

from lotto_studio.data import (  # noqa: E402
    daily, download, draws, due, fetch, publish, quality, snapshot, update)
from lotto_studio.ui import health_view, local_data  # noqa: E402

COLUMNS = {c: c for c in ("period", "draw_date", *draws.MAIN, "extra")}
NAMES = {"L": "大樂透", "P": "威力彩"}
ON = {k: quality.Source(official=True, analysis_confirmed=True, download_confirmed=True,
                        origin=quality.SOURCES[k].origin)
      for k in (daily.SOURCE_ID, download.SOURCE_ID)}
SATURDAY = "2000-01-08T00:31:00+08:00"  # Saturday: L of Friday the 7th fell due at 00:30


def cells(numbers: str, name: str = "number") -> str:
    return "<table><tr>" + "".join(f"<td class={name}>{n}</td>" for n in numbers.split()) + "</tr></table>"


def panel(game: str, seq: int, day: str, main: str = "01 02 03 04 05 06", extra: str = "07",
          drawn: str = "03 01 02 06 05 04") -> str:
    area, special = ("第1區", "第2區") if game == "P" else ("", "特別號")
    month, dom = day.split("-")
    return f"""<table><tr><td class="x"> 遊 戲</td><td>
      {NAMES[game]}</td></tr><tr><td>期 別</td><td> 第 <span id="{game}638DrawTerm">089{seq:06d}</span> 期</td></tr>
      <tr><td>開獎日期</td><td> 民國&nbsp;&nbsp;<span>089 年 {month} 月 {dom} 日 </span></td></tr>
      <tr><td>兌獎期限</td><td> 至 &nbsp; <span>089 年 4 月 10 日 </span>(註1)</td></tr>
      <tr><td>本期中獎號碼</td><td>{area}依大小順序排列： {cells(main)} {special}：{cells(extra, "number_special")}
      {area}依開出順序排列：{cells(drawn)}</td></tr></table>獎金分配表 1,234"""


def page(lotto: str | None = None, power: str | None = None, tail: str = "") -> bytes:
    lotto = panel("L", 2, "01-07") if lotto is None else lotto
    power = panel("P", 2, "01-06") if power is None else power
    old = f"<!-- {panel('L', 1, '01-04')} -->"  # unused panels sit in comments
    return ("\ufeff<html><meta charset=big5><body>威力彩 大樂透 " + power + old + lotto
            + "<td>遊 戲</td><td>今彩539</td>頭獎商店" + tail + "</body></html>").encode()


class Site:
    """Fake opener under the real Fetcher. ``answers``: URL part -> status or body."""

    def __init__(self, body: bytes | Callable[[], bytes] = b"", **answers: object) -> None:
        self.body, self.answers = body or page(), {"robots": 404, "page": 200} | answers
        self.calls: list[str] = []

    def open(self, url: str, timeout: float) -> io.BytesIO:
        self.calls.append(url)
        answer = self.answers["robots" if url.endswith("robots.txt") else "page"]
        if isinstance(answer, Exception):
            raise answer
        if answer != 200 and not isinstance(answer, bytes):
            headers = {"Retry-After": self.answers["wait"]} if "wait" in self.answers else {}
            raise urllib.error.HTTPError(url, answer, "x", headers, None)
        body = self.body() if callable(self.body) else self.body
        reply = io.BytesIO(answer if isinstance(answer, bytes) else body)
        reply.headers = {"Content-Length": str(len(reply.getvalue()))}
        if self.answers.get("modified"):
            reply.headers["Last-Modified"] = self.answers["modified"]
        return reply


class Base(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.now = datetime.fromisoformat(SATURDAY)
        stamp = lambda: self.now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
        for patch in (mock.patch.dict(quality.SOURCES, ON), mock.patch.object(daily, "now_utc", stamp),
                      mock.patch.object(update, "now_utc", stamp)):
            patch.start()
            self.addCleanup(patch.stop)
        self.yearly("L", (1, "2000-01-04"))
        self.yearly("P", (1, "2000-01-03"))

    def yearly(self, game: str, *rows: tuple[int, str], extra: int = 7) -> None:
        text = ",".join(COLUMNS) + "\n" + "".join(
            f"089{seq:06d},{day},1,2,3,4,5,6,{extra}\n" for seq, day in rows)
        update.import_csv(self.data, game, text.encode(), download.SOURCE_ID, "test", COLUMNS,
                          "%Y-%m-%d", None)

    def read(self, site: Site) -> dict[str, object]:
        return daily.run(fetch.Fetcher(opener=site.open, sleep=lambda s: None, attempts=1),
                         self.data, self.now)

    def stored(self, game: str) -> list[str]:
        rows = daily.load(self.data, game)
        return [] if rows is None else list(rows["period"])


class PageTest(Base):
    def test_only_period_date_and_numbers_are_taken(self) -> None:
        site = Site()
        self.assertEqual(self.read(site), {"status": "ok", "stored": ["L", "P"]})
        self.assertEqual(site.calls, ["https://lotto.ctbcbank.com/robots.txt", fetch.DAILY_URL])
        row = daily.load(self.data, "L").iloc[0]
        self.assertEqual((row["period"], row["draw_date"], [row[m] for m in draws.MAIN], row["extra"],
                          row["source_id"]),
                         ("089000002", "2000-01-07", [1, 2, 3, 4, 5, 6], 7, daily.SOURCE_ID))
        # the yearly files stay as they were
        self.assertEqual(len(due.stored_dates(self.data, "L")), 1)
        self.assertNotIn(daily.SOURCE_ID.encode(),
                         (self.data / "observations" / "draws_L.csv").read_bytes())

    def test_anything_unexpected_rejects_the_whole_page_and_stops(self) -> None:
        good = panel("L", 2, "01-07")
        cases = {
            "period skips one": page(panel("L", 3, "01-07")),
            "period repeats": page(panel("L", 1, "01-07")),
            "not a draw day": page(panel("L", 2, "01-06")),
            "future": page(panel("L", 3, "01-11")),
            "older than stored": page(panel("L", 0, "01-01")),
            "stored date, other numbers": page(panel("L", 1, "01-04", extra="08")),
            "no such day": page(panel("L", 2, "02-31")),
            "five numbers": page(panel("L", 2, "01-07", main="01 02 03 04 05")),
            "seven numbers": page(panel("L", 2, "01-07", drawn="03 01 02 06 05 04 07")),
            "listings differ": page(panel("L", 2, "01-07", drawn="03 01 02 06 05 08")),
            "not ascending": page(panel("L", 2, "01-07", main="02 01 03 04 05 06")),
            "repeated": page(panel("L", 2, "01-07", main="01 01 03 04 05 06", drawn="01 03 01 04 05 06")),
            "out of range": page(panel("L", 2, "01-07", main="01 02 03 04 05 50",
                                       drawn="50 01 02 03 04 05")),
            "special repeats a main number": page(panel("L", 2, "01-07", extra="06")),
            "second area out of range": page(power=panel("P", 2, "01-06", extra="09")),
            "a game is missing": page(""), "a game is there twice": page(good + good),
            "label changed": page(good.replace("開出順序", "搖出順序")),
            "empty term": page(good.replace("089000002", "")),
            "not UTF-8": page() + b"\xff", "another page": b"<html>hello</html>",
        }
        for name, body in cases.items():
            with self.subTest(name=name):
                site = Site(body)
                result = self.read(site)
                self.assertEqual((result["status"], self.stored("L"), self.stored("P")),
                                 ("stopped", [], []))
                self.assertNotRegex(str(result["detail"]), r"0890|\b0[1-9]\b")
                self.now += timedelta(hours=2)
                self.assertEqual(self.read(site)["status"], "idle")  # also a day later: below
                self.assertEqual(len(site.calls), 2)
                self.now -= timedelta(hours=2)
                (self.data / daily.STOP_FILE).unlink()
                (self.data / daily.LOG_FILE).unlink()

    def test_wording_about_rights_or_robots_stops_and_is_not_kept(self) -> None:
        for text in ("使用條款", "著 作 權所有", "禁<b>止</b>轉載", "Copyright 2000", "請勿以機器人查詢",
                     "<meta name=robots content=x>", "請輸入驗證碼", "Request Rejected", "自動讀取", "© 2000 某公司", "&copy; 某公司", "ⓒ 某公司",
                     "All rights <i>reserved</i>.", "智慧財產權所有", "不得轉貼", "請勿引用",
                     "未經同意不得使用", "未經授權", "須取得授權", "請勿複製", "侵權必究"):
            with self.subTest(text=text):
                self.assertEqual(self.read(Site(page(tail=text)))["status"], "stopped")
                self.assertEqual(self.stored("L"), [])
                self.assertFalse(any("result-page" in line for line in
                                     (self.data / "manifest.jsonl").read_text("utf-8").splitlines()))
                (self.data / daily.STOP_FILE).unlink()
                (self.data / daily.LOG_FILE).unlink()

    def test_a_new_year_starts_at_one(self) -> None:
        self.yearly("L", (105, "2000-12-29"))
        self.yearly("P", (104, "2000-12-28"))
        self.now = datetime.fromisoformat("2001-01-03T00:31:00+08:00")
        lotto = panel("L", 1, "01-02").replace("089", "090")
        power = panel("P", 1, "01-01").replace("089", "090")
        self.assertEqual(self.read(Site(page(lotto, power))), {"status": "ok", "stored": ["L", "P"]})


class AccessTest(Base):
    def test_one_read_per_draw_and_only_after_it_is_due(self) -> None:
        site = Site()
        self.yearly("P", (2, "2000-01-06"))
        self.now -= timedelta(minutes=2)
        self.assertEqual((self.read(site)["status"], site.calls), ("idle", []))
        self.now += timedelta(minutes=2)
        self.read(site)
        for hours in (1, 24, 24):
            self.now += timedelta(hours=hours)
            self.assertEqual(self.read(site)["status"], "idle")
        self.assertEqual(len(site.calls), 2)

    def test_four_reads_at_the_set_times(self) -> None:
        for site in (Site(page=503), Site(robots=503), Site(page=ConnectionResetError("x")),
                     Site(page(panel("L", 1, "01-04")))):  # the last: not updated yet
            with self.subTest(answers=site.answers):
                start, seen = datetime.fromisoformat(SATURDAY).replace(minute=30), []
                for minutes in range(0, 24 * 60, 5):
                    self.now = start + timedelta(minutes=minutes)
                    before = len(site.calls)
                    self.read(site)
                    if len(site.calls) > before:
                        seen.append(self.now.strftime("%H:%M"))
                self.assertEqual(seen, ["00:30", "01:45", "07:30", "13:00"])
                self.assertFalse((self.data / daily.STOP_FILE).exists())
                (self.data / daily.LOG_FILE).unlink()
                (self.data / "daily" / "draws_P.csv").unlink(missing_ok=True)

    def test_reads_are_never_closer_than_an_hour(self) -> None:
        site = Site(page=503)
        self.now = datetime.fromisoformat("2000-01-08T07:20:00+08:00")  # the first came late
        for minutes, status in ((0, "failed"), (10, "idle"), (49, "idle"), (1, "failed")):
            self.now += timedelta(minutes=minutes)
            self.assertEqual(self.read(site)["status"], status)

    def test_the_page_time_is_logged(self) -> None:
        for header, logged in (("Fri, 07 Jan 2000 16:00:01 GMT", "2000-01-07T16:00:01Z"),
                               ("yesterday", None), (None, None)):
            with self.subTest(header=header):
                self.read(Site(modified=header))
                self.assertEqual(daily.read_log(self.data)[-1]["page_modified"], logged)
                (self.data / daily.LOG_FILE).unlink()
                for game in NAMES:
                    (self.data / "daily" / f"draws_{game}.csv").unlink()

    def test_a_longer_wait_is_kept(self) -> None:
        site = Site(page=503, wait="7200")  # longer than until the second read
        self.read(site)
        self.now += timedelta(minutes=119)
        self.assertEqual(self.read(site)["status"], "idle")
        self.now += timedelta(minutes=1)
        self.assertEqual(self.read(site)["status"], "failed")

    def test_a_wait_reaches_beyond_the_next_draw(self) -> None:
        site = Site(page=503, wait=str(10 * 86400))
        self.read(site)
        start = self.now
        for days, status in ((4, "idle"), (7, "idle"), (11, "failed")):  # after a draw each
            self.now = start + timedelta(days=days)
            self.assertEqual(self.read(site)["status"], status)

    def test_a_read_counts_even_if_nothing_can_be_stored(self) -> None:
        full, site = OSError(28, "No space left on device"), Site()
        with mock.patch.object(daily, "save_raw", side_effect=full):
            for _ in range(10):
                with contextlib.suppress(OSError):
                    self.read(site)
                self.now += timedelta(minutes=1)
        self.assertEqual(len(site.calls), 2)

    def test_no_read_that_cannot_be_counted(self) -> None:
        for broken in ("write", "read"):
            site = Site()
            with self.subTest(broken=broken), tempfile.TemporaryDirectory() as other:
                if broken == "write":  # an append that gets lost
                    patch = mock.patch.object(daily, "LOG_FILE", str(Path(other) / "x" / "y"))
                else:
                    (self.data / daily.LOG_FILE).mkdir()
                    patch = contextlib.nullcontext()
                with patch, self.assertRaises(OSError):
                    self.read(site)
                self.assertEqual(site.calls, [])

    def test_a_line_cut_off_does_not_swallow_the_next(self) -> None:
        site = Site(page=503)
        (self.data / daily.LOG_FILE).write_text('{"at": "2000-01-0')
        for _ in range(3):
            self.read(site)
        self.assertEqual(len(site.calls), 2)

    def test_a_refusal_holds_without_the_stop_file(self) -> None:
        site, real = Site(page=403), daily.write_atomic

        def write(path: Path, content: bytes) -> None:
            if path.name == daily.STOP_FILE:
                raise OSError(28, "No space left on device")
            real(path, content)

        with mock.patch.object(daily, "write_atomic", write):
            self.assertEqual(self.read(site)["status"], "stopped")
        self.assertFalse((self.data / daily.STOP_FILE).exists())
        self.now += timedelta(days=4)
        self.assertEqual((self.read(site)["status"], len(site.calls)), ("idle", 2))
        self.assertTrue(daily.resume(self.data))
        self.assertEqual(self.read(site)["status"], "stopped")

    def test_refusals_stop_until_a_person_resumes(self) -> None:
        no = b"User-agent: *\nDisallow: /result_all.htm\n"
        slow = b"User-agent: *\nCrawl-delay: 600\n"
        for site, count in ((Site(page=403), 2), (Site(page=429), 2), (Site(page=404), 2),
                            (Site(page=302), 2), (Site(robots=301), 1),
                            (Site(robots=403), 1), (Site(robots=429), 1), (Site(robots=no), 1),
                            (Site(robots=slow), 1), (Site(robots=b"<html>"), 1),
                            (Site(page=503, wait="soon"), 2)):
            with self.subTest(answers=site.answers):
                self.now = datetime.fromisoformat(SATURDAY)
                self.assertEqual(self.read(site)["status"], "stopped")
                self.now += timedelta(days=4)  # L of the 11th fell due: a new draw changes nothing
                self.assertEqual(self.read(site)["status"], "idle")
                self.assertEqual(len(site.calls), count)
                self.assertTrue(daily.resume(self.data))
                self.assertFalse(daily.resume(self.data))
                self.assertNotEqual(self.read(site)["status"], "idle")
                (self.data / daily.STOP_FILE).unlink()
                (self.data / daily.LOG_FILE).unlink()

    def test_robots_rules_that_allow_the_page(self) -> None:
        self.assertEqual(self.read(Site(robots=b"User-agent: *\nDisallow: /admin\n"))["status"], "ok")

    def test_only_that_page_no_other_host_and_a_neutral_name(self) -> None:
        for path in ("/", "/result_all.htm?x=1", "/news.htm", "/result_all.html"):
            with self.subTest(path=path), self.assertRaises(fetch.AccessDenied):
                fetch.check_url(f"https://{fetch.DAILY_HOST}{path}")
        guard = fetch._GuardedRedirect()
        zipped = f"https://{fetch.CDN_HOST}/robots.txt"
        for old, new in ((fetch.DAILY_URL, zipped), (zipped, fetch.DAILY_URL),
                         (fetch.DAILY_URL, "https://www.ctbcbank.com/"),
                         (fetch.DAILY_URL, fetch.DAILY_URL),  # nor on the same site
                         (f"https://{fetch.DAILY_HOST}/robots.txt", fetch.DAILY_URL)):
            with self.subTest(old=old, new=new), self.assertRaises(fetch.AccessDenied):
                guard.redirect_request(urllib.request.Request(old), None, 302, "x", {}, new)
        self.assertNotIn("lotto", fetch.user_agent(fetch.DAILY_URL))
        self.assertEqual(fetch.user_agent(zipped), fetch.USER_AGENT)

    def test_switched_off_requests_nothing(self) -> None:
        site = Site()
        with mock.patch.dict(quality.SOURCES, {daily.SOURCE_ID: quality.Source(True, True)}):
            self.assertEqual(self.read(site)["status"], "idle")
        self.assertEqual(site.calls, [])

    def test_switched_off_uses_no_stored_row_either(self) -> None:
        self.read(Site())
        self.assertEqual(local_data.load(str(self.data), "L").last_period, "089000002")
        with mock.patch.dict(quality.SOURCES, {daily.SOURCE_ID: quality.Source(True, True)}), \
                mock.patch.object(local_data, "_now", lambda: self.now):
            self.assertEqual(local_data.load(str(self.data), "L").last_period, "089000001")
            health = local_data.load_health(str(self.data), "L")
            report = due.report(self.data, self.now, "20:30", 4)["L"]
        self.assertEqual((health.daily_draw, health.overdue, report["overdue"],
                          report["awaiting_yearly"]), ({}, ("2000-01-07",), ["2000-01-07"], []))


class ReleaseTest(unittest.TestCase):
    def test_sent_encrypted_in_its_own_file_but_not_published(self) -> None:
        source = quality.SOURCES[daily.SOURCE_ID]
        self.assertTrue(source.download_confirmed)
        self.assertFalse(source.redistribution_confirmed)
        self.assertNotIn(daily.SOURCE_ID, publish.CLOUD_TRANSFER_ALLOWED)
        self.assertEqual(publish.DAILY_TRANSFER_ALLOWED, {daily.SOURCE_ID})


class ReconcileTest(Base):
    def files(self) -> dict[str, bytes]:
        return {folder: (self.data / folder / "draws_L.csv").read_bytes()
                for folder in ("observations", "canonical", "quarantine")}

    def test_equal_rows_are_confirmed(self) -> None:
        self.read(Site())
        self.yearly("L", (1, "2000-01-04"), (2, "2000-01-07"))
        report = due.report(self.data, self.now, "20:30", 4)
        self.assertEqual((report["L"]["awaiting_yearly"], report["P"]["awaiting_yearly"]),
                         ([], ["2000-01-06"]))
        self.assertEqual(daily.mismatched(self.data, "L"), [])

    def test_only_the_daily_row_is_set_aside(self) -> None:
        """Other numbers; the same period on another date; the same date, another period."""
        cases = (((2, "2000-01-07"), 8, []), ((2, "2000-01-08"), 7, ["2000-01-07"]),
                 ((3, "2000-01-07"), 7, []))
        for row, extra, late in cases:
            with self.subTest(row=row), tempfile.TemporaryDirectory() as tmp:
                self.data = Path(tmp)
                self.yearly("L", (1, "2000-01-04"))
                self.yearly("P", (1, "2000-01-03"))
                self.read(Site())
                self.yearly("L", row, extra=extra)
                files, period = self.files(), f"089{row[0]:06d}"
                self.assertEqual(daily.mismatched(self.data, "L"), ["089000002"])
                self.assertNotIn(daily.SOURCE_ID.encode(), b"".join(files.values()))
                self.assertIn(period.encode(), files["canonical"])  # the yearly row is in use
                self.assertEqual(len(files["quarantine"].splitlines()), 1)
                report = due.report(self.data, self.now, "20:30", 4)["L"]
                self.assertEqual((report["awaiting_yearly"], report["overdue"]), ([], late))
                with mock.patch.object(local_data, "_now", lambda: self.now):
                    health = local_data.load_health(str(self.data), "L")
                self.assertEqual((health.daily_mismatch, health.daily_draw, health.rows,
                                  health.latest_draw["period"]), (("089000002",), {}, 2, period))
                self.assertEqual(health.overdue, tuple(late))
                self.assertNotIn("待年度檔核對", str(local_data.load(str(self.data), "L").notes))
                publish._checked(self.data, "observations/draws_L.csv")  # may still be sent
                self.assertEqual(self.files(), files)

    def test_a_set_aside_row_is_no_basis_for_the_next_period(self) -> None:
        self.read(Site())
        self.yearly("L", (3, "2000-01-07"))  # so the 11th is period 4, not 3
        self.now = datetime.fromisoformat("2000-01-12T00:31:00+08:00")
        power = panel("P", 3, "01-10")
        self.assertEqual(self.read(Site(page(panel("L", 4, "01-11"), power)))["stored"], ["L", "P"])
        self.assertEqual(local_data.load(str(self.data), "L").last_period, "089000004")
        (self.data / "daily" / "draws_L.csv").unlink()
        (self.data / daily.LOG_FILE).unlink()
        self.assertEqual(self.read(Site(page(panel("L", 3, "01-11"), power)))["status"], "stopped")

    def test_the_snapshot_holds_the_daily_rows(self) -> None:
        self.read(Site())
        made = Path(snapshot.create(self.data, "x")["path"])
        self.assertTrue((made / "daily" / "draws_L.csv").is_file())
        self.assertTrue((made / daily.LOG_FILE).is_file())
        self.assertEqual(snapshot.verify(made), [])


class DisplayTest(Base):
    def verdicts(self) -> tuple[dict[str, local_data.Health], list[tuple[str, str]]]:
        with mock.patch.object(local_data, "_now", lambda: self.now):
            reports = {g: local_data.load_health(str(self.data), g) for g in NAMES}
            return reports, health_view._verdicts(reports)

    def hold(self, game: str, days: list[tuple[int, str]]) -> None:
        """Daily rows as read on earlier days."""
        table = pd.DataFrame([{"period": f"089{seq:06d}", "draw_date": day, "extra": "7",
                               **{m: str(i + 1) for i, m in enumerate(draws.MAIN)}}
                              for seq, day in days], dtype="string")
        rows = draws.normalise(table, game, COLUMNS, "%Y-%m-%d", daily.SOURCE_ID,
                               "2000-01-08T00:00:00Z")
        (self.data / "daily").mkdir(exist_ok=True)
        rows.to_csv(self.data / "daily" / f"draws_{game}.csv", index=False)

    def test_an_old_gap_stays_visible_whatever_daily_rows_follow(self) -> None:
        self.now = datetime.fromisoformat("2000-03-11T00:31:00+08:00")  # Saturday
        days = [date(2000, 1, 5) + timedelta(n) for n in range(66)]
        gaps = {}
        for game, weekdays in (("L", (1, 4)), ("P", (0, 3))):
            drawn = [(n, d.isoformat()) for n, d in
                     enumerate((d for d in days if d.weekday() in weekdays), 2)]
            self.hold(game, [row for row in drawn if row[1] >= "2000-02"])
            gaps[game] = [day for _, day in drawn if day < "2000-02"]
        self.assertGreater(self.now.date() - date.fromisoformat(gaps["L"][-1]), timedelta(35))
        report = due.report(self.data, self.now, "20:30", 4)
        reports, verdicts = self.verdicts()
        for game, gap in gaps.items():
            self.assertEqual((report[game]["overdue"], report[game]["late"]), (gap, True))
            self.assertEqual(list(reports[game].overdue), gap)
        self.assertEqual({kind for kind, _ in verdicts}, {"error"})
        self.assertNotIn("資料正常", str(verdicts))

    def test_a_damaged_daily_file_costs_only_its_rows(self) -> None:
        self.read(Site())
        path = self.data / "daily" / "draws_L.csv"
        good = path.read_bytes()
        # a number too large for a column of integers is OverflowError, not ValueError
        head, line = good.splitlines()[:2]
        cells = line.split(b",")
        cells[head.split(b",").index(b"extra")] = b"9" * 25
        huge = good.replace(line, b",".join(cells))
        for content, why in ((good[:-9], "unreadable"), (b"", "unreadable"), (huge, "unreadable"),
                             (good.replace(b"2000-01-07", b"2000-01-06"), "unreadable"),
                             ((self.data / "daily" / "draws_P.csv").read_bytes(), "unreadable"),
                             (good + good.splitlines(True)[1], "unreadable"),
                             ((self.data / "observations" / "draws_L.csv").read_bytes(), "source"),
                             (bytes(1_000_000), "size")):
            with self.subTest(why=why, start=content[:20]):
                path.write_bytes(content)
                data, (reports, verdicts) = local_data.load(str(self.data), "L"), self.verdicts()
                self.assertEqual((data.problem, data.last_period, len(data.history)),
                                 ("", "089000001", 1))
                self.assertEqual((reports["L"].problem, reports["L"].rows, reports["P"].rows,
                                  reports["L"].daily_skipped), ("", 1, 2, why))
                self.assertIn("每日來源未採用：大樂透", str(verdicts))
                self.assertEqual(due.report(self.data, self.now, "20:30", 4)["L"]["overdue"],
                                 ["2000-01-07"])

    def test_a_stop_is_shown(self) -> None:
        self.read(Site())
        self.assertNotIn("每日來源已停止", str(self.verdicts()[1]))
        self.now = datetime.fromisoformat("2000-01-12T00:31:00+08:00")
        self.read(Site(page=403))
        self.assertIn("每日來源已停止", str(self.verdicts()[1]))
        daily.resume(self.data)
        self.assertNotIn("每日來源已停止", str(self.verdicts()[1]))

    def test_continuing_rows_are_calculated_with_and_marked(self) -> None:
        self.read(Site())
        with mock.patch.object(local_data, "_now", lambda: self.now):
            health = local_data.load_health(str(self.data), "L")
        self.assertEqual((health.daily_draw["period"], health.daily_used, health.overdue),
                         ("089000002", True, ()))
        data = local_data.load(str(self.data), "L")
        self.assertEqual((data.last_period, data.newer_unverified), ("089000002", False))
        self.assertTrue(any("待年度檔核對" in note for note in data.notes))

    def test_a_row_after_a_gap_is_shown_but_not_calculated_with(self) -> None:
        self.now = datetime.fromisoformat("2000-01-12T00:31:00+08:00")
        self.read(Site(page(panel("L", 3, "01-11"), panel("P", 3, "01-10"))))
        with mock.patch.object(local_data, "_now", lambda: self.now):
            health = local_data.load_health(str(self.data), "L")
        self.assertEqual((health.daily_draw["period"], health.daily_used, health.latest_draw["period"],
                          health.rows), ("089000003", False, "089000001", 1))
        self.assertEqual(health.overdue, ("2000-01-07",))
        data = local_data.load(str(self.data), "L")
        self.assertEqual((data.last_period, len(data.history), data.newer_unverified),
                         ("089000001", 1, True))
        # once the yearly file fills the gap, the row continues it
        self.yearly("L", (2, "2000-01-07"))
        self.assertEqual(local_data.load(str(self.data), "L").last_period, "089000003")


class CommandTest(Base):
    """``update``, ``due`` and ``status`` with both sources."""

    def cli(self, *argv: str, site: Site | None = None, yearly: object = None) -> tuple[int, str]:
        site, now = site or Site(), self.now

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):  # type: ignore[no-untyped-def]
                return now.astimezone(tz)

        out, err, real = io.StringIO(), io.StringIO(), fetch.Fetcher
        self.asked: list[object] = []

        def run_update(*args: object) -> dict[str, object]:
            self.asked.append(args)
            if isinstance(yearly, Exception):
                raise yearly
            return {"import": {"failures": []}}

        with mock.patch.object(data_cli, "datetime", Clock), \
                mock.patch.object(data_cli, "Fetcher", lambda **k: real(
                    opener=site.open, sleep=lambda s: None, **k)), \
                mock.patch.object(update, "run_update", run_update), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = data_cli.main(["--data-dir", str(self.data), *argv])
        return code, out.getvalue() + err.getvalue()

    def test_neither_source_stops_the_other(self) -> None:
        down = fetch.FetchError("1 attempts failed at cdn.example/robots.txt, last: HTTP 503", 503)
        no = fetch.AccessDenied("HTTP 403")
        for site, yearly, code, stored in (
                (Site(), None, 0, True), (Site(), down, 4, True), (Site(), no, 4, True),
                (Site(page=503), None, 4, False), (Site(page=503), down, 1, False),
                (Site(page=403), down, 1, False), (Site(page=503), no, 1, False),
                (Site(page=403), no, 2, False)):
            with self.subTest(site=site.answers, yearly=yearly):
                self.assertEqual(self.cli("update", site=site, yearly=yearly)[0], code)
                self.assertEqual((len(self.asked), bool(self.stored("L"))), (1, stored))
                entry = daily.read_log(self.data)[-1]
                self.assertEqual(entry["host"], "lotto.ctbcbank.com")
                if entry["status"] != "ok":
                    self.assertIn("lotto.ctbcbank.com/result_all.htm", entry["detail"])
                for name in ("daily/draws_L.csv", "daily/draws_P.csv", daily.LOG_FILE, daily.STOP_FILE):
                    (self.data / name).unlink(missing_ok=True)

    def test_a_broken_log_or_file_never_holds_up_the_yearly_files(self) -> None:
        log, rows = self.data / daily.LOG_FILE, self.data / "daily" / "draws_L.csv"
        rows.parent.mkdir()
        naive = '{"at": "2000-01-08T00:30:30", "status": "failed", "for": {}, "until": 1}\n'
        for name, make, undo in (
                ("no file", log.mkdir, log.rmdir),
                ("no zone", lambda: log.write_text(naive), log.unlink),
                ("damaged rows", lambda: rows.write_bytes(b"x"), rows.unlink),
                ("another error", lambda: None, lambda: None)):
            with self.subTest(name=name):
                make()
                error = RuntimeError("x") if name == "another error" else None
                with mock.patch.object(daily, "wanted", side_effect=error,
                                       wraps=None if error else daily.wanted):
                    self.cli("update", site=Site(page=503))
                self.assertEqual(len(self.asked), 1)
                code, text = self.cli("status")
                self.assertEqual(code, 1)
                problems = json.loads(text)["problems"]
                if name == "no file":
                    self.assertIn("daily_unreadable", problems)
                elif name == "damaged rows":
                    self.assertIn("daily_skipped_L_unreadable", problems)
                self.assertNotIn(self.cli("due")[0], (0, 1))
                undo()
                log.unlink(missing_ok=True)

    def test_status_exits_non_zero_for_an_old_gap(self) -> None:
        self.now = datetime.fromisoformat("2000-03-11T00:31:00+08:00")
        DisplayTest.hold(self, "L", [(18, "2000-03-07"), (19, "2000-03-10")])
        code, text = self.cli("status")
        self.assertEqual(code, 1)
        self.assertIn("stale_L", json.loads(text)["problems"])
        self.assertEqual(json.loads(text)["games"]["L"]["overdue"][0], "2000-01-07")

    def test_a_repeat_asks_only_the_daily_page(self) -> None:
        self.assertEqual(self.cli("update", "--retry", site=Site(page=503))[0], 1)
        self.assertEqual(self.asked, [])
        self.cli("update", "--years", "89")
        self.assertEqual(len(self.asked), 1)
        off = {daily.SOURCE_ID: quality.Source(True, True)}
        with mock.patch.dict(quality.SOURCES, off):  # as before: every repeat asks the files
            self.cli("update", "--retry")
        self.assertEqual(len(self.asked), 1)

    def test_due_and_status_follow_the_daily_page(self) -> None:
        self.assertEqual(self.cli("due")[0], 6)
        self.cli("update", site=Site(page=403))
        self.assertEqual(self.cli("due")[0], 5)  # stopped: no repeat, the files are still asked
        code, text = self.cli("status")
        self.assertEqual(code, 1)
        self.assertIn("daily_stopped", json.loads(text)["problems"])
        self.assertIn("resumed", self.cli("daily-resume")[1])
        self.now += timedelta(hours=2)
        self.assertEqual(self.cli("update")[0], 0)
        self.assertEqual(self.cli("due")[0], 5)  # held, but still to be confirmed
        text = self.cli("status")[1]
        self.assertFalse([p for p in json.loads(text)["problems"] if "daily" in p or "stale" in p])

    def test_status_names_a_damaged_daily_file(self) -> None:
        self.read(Site())
        path = self.data / "daily" / "draws_L.csv"
        for content, why in ((path.read_bytes()[:-9], "unreadable"),
                             (bytes(daily.MAX_DAILY + 1), "size")):
            path.write_bytes(content)
            code, text = self.cli("status")
            with self.subTest(why=why):
                self.assertEqual(code, 1)
                self.assertIn(f"daily_skipped_L_{why}", json.loads(text)["problems"])

    def nights(self, site: Site, until: str, restarts: int = 0) -> tuple[list[str], int]:
        """The container's loop from Friday noon on. (times of the reads, yearly requests)"""
        env = {"LOTTO_CODE_SHA": "a" * 40, "LOTTO_CODE_DIGEST": nas_run.code_digest(ROOT),
               "LOTTO_DATA_DIR": str(self.data)}
        reads, yearly, end = [], 0, datetime.fromisoformat(until + "+08:00")

        def run(command: list[str], timeout: float) -> mock.Mock:
            nonlocal yearly
            before = len(site.calls)
            code = self.cli(*command[6:], site=site)[0]
            yearly += len(self.asked)
            if len(site.calls) > before:
                reads.append(self.now.strftime("%d %H:%M"))
            return mock.Mock(returncode=code)

        self.now = datetime.fromisoformat("2000-01-07T12:00:00+08:00")
        while True:
            self.now, full = nas_run.next_wake(self.now, "20:30", 4)
            if self.now > end:
                return reads, yearly
            for _ in range(1 + restarts):  # a restart at the same moment runs it once more
                with contextlib.redirect_stdout(io.StringIO()):
                    (nas_run.run_scheduled if full else nas_run.run_daily)(env, ROOT, run)

    def test_a_draw_first_shown_at_the_fourth_read_is_stored(self) -> None:
        self.yearly("P", (2, "2000-01-06"))
        reads, yearly = self.nights(Site(
            lambda: page() if self.now.hour >= 12 else page(panel("L", 1, "01-04"))),
            "2000-01-09T00:00")
        self.assertEqual(reads, ["08 00:30", "08 01:45", "08 07:30", "08 13:00"])
        self.assertEqual((self.stored("L"), yearly), (["089000002"], 1))
        self.assertTrue((self.data / "releases").is_dir())
        self.assertEqual([e["status"] for e in daily.read_log(self.data)],
                         ["started", "not_updated"] * 3 + ["started", "ok"])

    def test_restarts_add_no_reads_and_four_are_all(self) -> None:
        self.yearly("P", (2, "2000-01-06"))
        reads, _ = self.nights(Site(page=503), "2000-01-09T12:00", restarts=2)
        self.assertEqual(reads, ["08 00:30", "08 01:45", "08 07:30", "08 13:00"])

    def test_status_reports_only_when_no_read_is_left(self) -> None:
        self.yearly("P", (2, "2000-01-06"))
        site = Site(page(panel("L", 1, "01-04")))
        for until, named in (("2000-01-08T08:00", False), ("2000-01-08T14:00", True)):
            with self.subTest(until=until):
                (self.data / daily.LOG_FILE).unlink(missing_ok=True)
                self.nights(site, until)
                self.now = datetime.fromisoformat(until + "+08:00")
                problems = json.loads(self.cli("status")[1])["problems"]
                self.assertEqual("daily_not_updated" in problems, named)

    def test_the_times_are_shared_and_avoid_the_reserved_hour(self) -> None:
        self.assertEqual(nas_run.READ_HOURS, daily.READ_HOURS)
        due_time = datetime.fromisoformat("2000-01-08T00:30:00+08:00")
        times = [due_time + timedelta(hours=h) for h in daily.READ_HOURS]
        self.assertTrue(all(b - a >= daily.MIN_WAIT for a, b in zip(times, times[1:])))
        for moment in times:
            minute = moment.hour * 60 + moment.minute
            self.assertFalse(19 * 60 + 15 <= minute <= 20 * 60 + 15)
            self.assertLess(moment - due_time, due.FRESH)


if __name__ == "__main__":
    unittest.main()

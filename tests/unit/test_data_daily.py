"""The daily result page (T-31): conditions of use and what rejects a page.

No draw record and no list of draw days is built (D-089). Where a test needs a read to take
place, two stand-ins are used: "a read is due now" (a clock reading) and known data without
any row. The page served is never a result page. So when reads happen, what a good page
yields and how it is checked against the yearly data are not tested here.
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
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts", "deploy/nas"):
    sys.path.insert(0, str(ROOT / extra))

import data_cli  # noqa: E402
import nas_run  # noqa: E402

from lotto_studio.data import (  # noqa: E402
    daily, draws, due, fetch, publish, quality, snapshot, store, update)
from lotto_studio.ui import health_view, local_data  # noqa: E402

ON = {daily.SOURCE_ID: quality.Source(official=True, analysis_confirmed=True,
                                     download_confirmed=True,
                                     origin=quality.SOURCES[daily.SOURCE_ID].origin)}
NAMES = ("L", "P")
NOW = "2000-01-08T00:31:00+08:00"  # a clock reading
HEADER_ONLY = (",".join(draws.CANONICAL) + "\n").encode()
REAL_KNOWN = daily._known
NOT_A_RESULT_PAGE = b"<html>hello</html>"


class Site:
    """Fake opener under the real Fetcher. ``answers``: URL part -> status or body."""

    def __init__(self, body: bytes = NOT_A_RESULT_PAGE, **answers: object) -> None:
        self.body, self.answers = body, {"robots": 404, "page": 200} | answers
        self.calls: list[str] = []

    def open(self, url: str, timeout: float) -> io.BytesIO:
        self.calls.append(url)
        answer = self.answers["robots" if url.endswith("robots.txt") else "page"]
        if isinstance(answer, Exception):
            raise answer
        if answer != 200 and not isinstance(answer, bytes):
            headers = {"Retry-After": self.answers["wait"]} if "wait" in self.answers else {}
            raise urllib.error.HTTPError(url, answer, "x", headers, None)
        reply = io.BytesIO(answer if isinstance(answer, bytes) else self.body)
        reply.headers = {"Content-Length": str(len(reply.getvalue()))}
        if self.answers.get("modified"):
            reply.headers["Last-Modified"] = self.answers["modified"]
        return reply


class Base(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.now = datetime.fromisoformat(NOW)
        stamp = lambda: self.now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
        for patch in (mock.patch.dict(quality.SOURCES, ON), mock.patch.object(daily, "now_utc", stamp),
                      mock.patch.object(daily, "next_read", lambda *a: self.now),
                      mock.patch.object(daily, "_known",
                                        lambda d, game: draws.load_canonical(HEADER_ONLY))):
            patch.start()
            self.addCleanup(patch.stop)

    def read(self, site: Site) -> dict[str, object]:
        return daily.run(fetch.Fetcher(opener=site.open, sleep=lambda s: None, attempts=1),
                         self.data, self.now)

    def stored(self, game: str) -> list[str]:
        rows = daily.load(self.data, game)
        return [] if rows is None else list(rows["period"])

    def forget(self) -> None:
        for name in (daily.STOP_FILE, daily.LOG_FILE):
            (self.data / name).unlink(missing_ok=True)


class PageTest(Base):
    def test_a_page_that_is_not_the_result_page_stops_and_stores_nothing(self) -> None:
        for name, body in (("another page", NOT_A_RESULT_PAGE), ("empty", b"<html></html>"),
                           ("not UTF-8", NOT_A_RESULT_PAGE + b"\xff")):
            with self.subTest(name=name):
                with self.assertRaises(daily.PageError):
                    daily.parse_page(body)
                self.assertEqual(self.read(Site(body))["status"], "stopped")
                self.assertEqual((self.stored("L"), self.stored("P")), ([], []))
                self.forget()

    def test_nothing_is_asked_without_data_to_check_against(self) -> None:
        site = Site()
        with mock.patch.object(daily, "_known", REAL_KNOWN), \
                self.assertRaisesRegex(ValueError, "no yearly data"):
            self.read(site)
        self.assertEqual(site.calls, [])

    def test_wording_about_rights_or_robots_stops_and_is_not_kept(self) -> None:
        for text in ("使用條款", "著 作 權所有", "禁<b>止</b>轉載", "Copyright 2000", "請勿以機器人查詢",
                     "<meta name=robots content=x>", "請輸入驗證碼", "Request Rejected", "自動讀取", "© 2000 某公司", "&copy; 某公司", "ⓒ 某公司",
                     "All rights <i>reserved</i>.", "智慧財產權所有", "不得轉貼", "請勿引用",
                     "未經同意不得使用", "未經授權", "須取得授權", "請勿複製", "侵權必究"):
            with self.subTest(text=text):
                body = f"<html><meta charset=big5><body>{text}</body></html>".encode()
                result = self.read(Site(body))
                self.assertEqual(result["status"], "stopped")
                self.assertIn("wording", str(result["detail"]))
                self.assertEqual(self.stored("L"), [])
                self.assertFalse((self.data / "manifest.jsonl").exists())
                (self.data / daily.STOP_FILE).unlink()
                (self.data / daily.LOG_FILE).unlink()


class AccessTest(Base):
    def test_the_page_time_is_logged(self) -> None:
        for header, logged in (("Fri, 07 Jan 2000 16:00:01 GMT", "2000-01-07T16:00:01Z"),
                               ("yesterday", None), (None, None)):
            with self.subTest(header=header):
                self.read(Site(modified=header))
                self.assertEqual(daily.read_log(self.data)[-1]["page_modified"], logged)
                self.forget()

    def test_a_requested_wait_is_logged(self) -> None:
        self.read(Site(page=503, wait="7200"))
        self.assertEqual(daily.read_log(self.data)[-1]["until"], self.now.timestamp() + 7200)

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
        (self.data / daily.LOG_FILE).write_text('{"at": "20')
        daily.log(self.data, "stopped")
        self.assertEqual([e["status"] for e in daily.read_log(self.data)], ["stopped"])
        self.assertEqual(daily.halted(self.data), "stopped")

    def test_a_refusal_holds_without_the_stop_file(self) -> None:
        site, real = Site(page=403), daily.write_atomic

        def write(path: Path, content: bytes) -> None:
            if path.name == daily.STOP_FILE:
                raise OSError(28, "No space left on device")
            real(path, content)

        with mock.patch.object(daily, "write_atomic", write):
            self.assertEqual(self.read(site)["status"], "stopped")
        self.assertFalse((self.data / daily.STOP_FILE).exists())
        self.assertEqual(daily.halted(self.data), "stopped")
        self.assertTrue(daily.resume(self.data))
        self.assertEqual(daily.halted(self.data), "")

    def test_refusals_stop_until_a_person_resumes(self) -> None:
        no = b"User-agent: *\nDisallow: /result_all.htm\n"
        slow = b"User-agent: *\nCrawl-delay: 600\n"
        for site, count in ((Site(page=403), 2), (Site(page=429), 2), (Site(page=404), 2),
                            (Site(page=302), 2), (Site(robots=301), 1),
                            (Site(robots=403), 1), (Site(robots=429), 1), (Site(robots=no), 1),
                            (Site(robots=slow), 1), (Site(robots=b"<html>"), 1),
                            (Site(page=503, wait="soon"), 2)):
            with self.subTest(answers=site.answers):
                self.assertEqual(self.read(site)["status"], "stopped")
                self.assertEqual((daily.halted(self.data), len(site.calls)), ("stopped", count))
                self.assertTrue(daily.resume(self.data))
                self.assertFalse(daily.resume(self.data))
                self.assertEqual(daily.halted(self.data), "")
                self.forget()

    def test_robots_rules_that_allow_the_page(self) -> None:
        site = Site(robots=b"User-agent: *\nDisallow: /admin\n")
        self.read(site)
        self.assertEqual(site.calls[-1], fetch.DAILY_URL)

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


class ReleaseTest(unittest.TestCase):
    def test_sent_encrypted_in_its_own_file_but_not_published(self) -> None:
        source = quality.SOURCES[daily.SOURCE_ID]
        self.assertTrue(source.download_confirmed)
        self.assertFalse(source.redistribution_confirmed)
        self.assertNotIn(daily.SOURCE_ID, publish.CLOUD_TRANSFER_ALLOWED)
        self.assertEqual(publish.DAILY_TRANSFER_ALLOWED, {daily.SOURCE_ID})


class FileTest(Base):
    """The stored daily file, without any row."""

    def test_an_unfit_file_is_named_and_not_used(self) -> None:
        for content, why in ((b"opaque", "unreadable"), (b"", "unreadable"), (bytes(1_000_000), "size")):
            with self.subTest(why=why, start=content[:4]):
                self.assertEqual(daily.check_rows(content, "L"), (None, why))
        rows, reason = daily.check_rows(HEADER_ONLY, "L")
        self.assertEqual((len(rows), reason), (0, ""))

    def test_the_snapshot_holds_the_daily_folder_and_log(self) -> None:
        store.save_raw(self.data, b"opaque", "abstract-test", "test")
        (self.data / "daily").mkdir()
        (self.data / "daily" / "draws_L.csv").write_bytes(HEADER_ONLY)
        daily.log(self.data, "failed")
        made = Path(snapshot.create(self.data, "x")["path"])
        self.assertTrue((made / "daily" / "draws_L.csv").is_file())
        self.assertTrue((made / daily.LOG_FILE).is_file())
        self.assertEqual(snapshot.verify(made), [])

    def test_a_stop_is_shown(self) -> None:
        for halted, shown in (("stopped", True), ("", False)):
            with self.subTest(halted=halted):
                reports = {g: local_data.Health(daily_halted=halted) for g in NAMES}
                self.assertEqual("每日來源已停止" in str(health_view._verdicts(reports)), shown)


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
        for site, yearly, code in (
                (Site(page=503), None, 4), (Site(page=503), down, 1), (Site(page=403), down, 1),
                (Site(page=503), no, 1), (Site(page=403), no, 2)):
            with self.subTest(site=site.answers, yearly=yearly):
                self.assertEqual(self.cli("update", site=site, yearly=yearly)[0], code)
                self.assertEqual((len(self.asked), self.stored("L")), (1, []))
                entry = daily.read_log(self.data)[-1]
                self.assertEqual(entry["host"], "lotto.ctbcbank.com")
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

    def test_a_repeat_asks_only_the_daily_page(self) -> None:
        self.assertEqual(self.cli("update", "--retry", site=Site(page=503))[0], 1)
        self.assertEqual(self.asked, [])
        self.cli("update", "--years", "89")
        self.assertEqual(len(self.asked), 1)
        off = {daily.SOURCE_ID: quality.Source(True, True)}
        with mock.patch.dict(quality.SOURCES, off):  # as before: every repeat asks the files
            self.cli("update", "--retry")
        self.assertEqual(len(self.asked), 1)

    def test_status_names_a_stop_until_it_is_resumed(self) -> None:
        self.cli("update", site=Site(page=403))
        code, text = self.cli("status")
        self.assertEqual(code, 1)
        self.assertIn("daily_stopped", json.loads(text)["problems"])
        self.assertIn("resumed", self.cli("daily-resume")[1])
        self.assertNotIn("daily_stopped", json.loads(self.cli("status")[1])["problems"])

    def test_status_names_a_damaged_daily_file(self) -> None:
        path = self.data / "daily" / "draws_L.csv"
        path.parent.mkdir()
        for content, why in ((b"opaque", "unreadable"), (bytes(daily.MAX_DAILY + 1), "size")):
            path.write_bytes(content)
            code, text = self.cli("status")
            with self.subTest(why=why):
                self.assertEqual(code, 1)
                self.assertIn(f"daily_skipped_L_{why}", json.loads(text)["problems"])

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

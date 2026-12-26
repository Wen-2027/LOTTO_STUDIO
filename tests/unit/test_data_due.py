"""Official layout in ``update``, due draws and bounded retries (T-74).

No draw record is built (D-086): a yearly archive here holds the official header and no
row, and a stand-in accepts it after the real header check. Calendars are made up (ROC
years 998/999); what the imported rows then yield is not tested here.
"""
from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
import urllib.error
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

from lotto_studio.data import (  # noqa: E402
    draws, due, fetch, index, layout, quality, routine, schedule, update)
from lotto_studio.data.schedule import DrawCalendar, ScheduleRule  # noqa: E402

BASE = f"https://{fetch.CDN_HOST}/app/FilesForDownload/Download/LottoResult/"


def setUpModule() -> None:
    """These tests are about the yearly files; the daily page has test_data_daily."""
    for patch in (mock.patch.dict(quality.SOURCES, {"ctbc:result-page": quality.Source(True, True)}),
                  mock.patch.object(update, "import_csv", accept_header)):
        patch.start()
        unittest.addModuleCleanup(patch.stop)


def accept_header(data_dir: Path, game: str, raw: bytes, source_id: str, origin: str,
                  mapping: dict, date_format: str, first_period: str | None) -> tuple[dict, int]:
    """Stands in for update.import_csv: the real header check, then "one file added"."""
    try:
        draws.normalise(draws.read_csv(raw), game, mapping, date_format, source_id, "x")
    except draws.DataError as exc:
        if str(exc) != "no rows":
            raise
    return {}, 1


def at(day: str, clock: str = "12:00") -> datetime:
    return datetime.fromisoformat(f"{day}T{clock}:00+08:00")


def quiet(*argv: str) -> tuple[int, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = data_cli.main(list(argv))
    return code, out.getvalue()


def official_zip(year: str, games: str = "LP", broken: bool = False) -> bytes:
    """The official headers and no row; ``broken`` renames the period column."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for game in games:
            member, columns = layout.LAYOUT[game]
            header = ",".join(columns.values())
            archive.writestr(member.replace("*", "").replace(".csv", f"{year}.csv"),
                             "\ufeff" + (header.replace("期別", "abstract") if broken else header)
                             + "\n")
    return buffer.getvalue()


class Site:
    """Stands in for the fetcher; no network. ``fail_on`` picks which URLs raise."""

    def __init__(
        self, files: dict[str, bytes], error: Exception | None = None,
        fail_on: str = "", years: tuple[str, ...] = ("998", "999"),
    ) -> None:
        self.files, self.error, self.fail_on, self.years = files, error, fail_on, years
        self.min_interval, self.timeout = 0.0, 30.0
        self.calls: list[str] = []

    def get(self, url: str) -> bytes:
        self.calls.append(url)
        if url == fetch.PLATFORM_INDEX_URL:
            return json.dumps([dict.fromkeys(index.COLUMNS, "x") | {
                "資料所屬年度": year, "下載連結": f"{BASE}2{year}.zip"}
                for year in self.years]).encode()
        if self.error and self.fail_on in url:
            raise self.error
        return b"" if url.endswith("robots.txt") else self.files[url[-7:-4]]

    def zips(self) -> list[str]:
        return [u[-8:] for u in self.calls if u.endswith(".zip")]


def run_update(data: Path, site: Site, *extra: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(data_cli, "Fetcher", return_value=site), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = data_cli.main(["--data-dir", str(data), "update", *extra])
    return code, out.getvalue(), err.getvalue()


def log_entries(data: Path) -> list[dict]:
    text = (data / "update_log.jsonl").read_text("utf-8")
    return [json.loads(line) for line in text.splitlines()]


class OfficialLayoutTest(unittest.TestCase):
    def test_single_source_matches_the_acceptance_tool(self) -> None:
        self.assertEqual(layout.LAYOUT, owner_acceptance.LAYOUT)
        self.assertEqual(layout.DATE_FORMAT, owner_acceptance.DATE_FORMAT)
        plan = update.official_plan()
        self.assertEqual(set(plan), {"L", "P"})
        plan["L"].mapping["extra"] = "changed"
        self.assertNotEqual(layout.LAYOUT["L"][1]["extra"], "changed")

    def test_update_imports_without_a_plan_file(self) -> None:
        site = Site({"998": official_zip("998"), "999": official_zip("999")})
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(update, "import_csv", wraps=accept_header) as imported:
            code, out, err = run_update(Path(tmp), site)
            self.assertEqual(code, 0, err)
            result = json.loads(out)["import"]
            self.assertEqual(result["imported"], ["999:L", "999:P", "998:L", "998:P"])
            self.assertEqual((result["no_member"], result["failures"]), ([], []))
            for call in imported.call_args_list:
                game, mapping, date_format = call.args[1], call.args[5], call.args[6]
                self.assertEqual((mapping, date_format),
                                 (layout.LAYOUT[game][1], layout.DATE_FORMAT))

    def test_rate_limit_is_not_retried(self) -> None:
        for status, code, logged in ((429, 2, "rate_limited"), (503, 1, "failed")):
            site = Site({}, fetch.FetchError(f"HTTP {status}", status))
            with self.subTest(status=status), tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(run_update(Path(tmp), site)[0], code)
                self.assertEqual(log_entries(Path(tmp))[-1]["status"], logged)


class PartialImportTest(unittest.TestCase):
    FILES = {"997": official_zip("997"),
             "998": official_zip("998", broken=True),
             "999": official_zip("999")}

    def site(self) -> Site:
        return Site(self.FILES, years=("997", "998", "999"))

    def test_one_bad_year_is_reported_and_the_others_are_stored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            code, out, err = run_update(data, self.site())
            self.assertEqual(code, 4)
            result = json.loads(out)["import"]
            self.assertEqual(result["imported"], ["999:L", "999:P", "997:L", "997:P"])
            self.assertEqual([(f["year"], f["game"], f["error"]) for f in result["failures"]],
                             [("998", "L", "DataError"), ("998", "P", "DataError")])
            self.assertIn("import failed: 998 L DataError", err)
            self.assertEqual(log_entries(data)[-1]["status"], "partial")
            # Even when the year shows as a gap, the same bad file is not fetched daily.
            again = self.site()
            with mock.patch.object(update, "years_with_gaps", return_value={998}):
                self.assertEqual(run_update(data, again)[0], 4)
            self.assertEqual(again.zips(), ["2999.zip"])

    def test_failure_record_clears_once_the_year_imports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            run_update(data, self.site())
            failed = data / "import_failures.json"
            self.assertEqual(set(json.loads(failed.read_text("utf-8"))), {"998"})
            run_update(data, self.site(), "--years", "999")  # 998 not processed: kept
            self.assertEqual(set(json.loads(failed.read_text("utf-8"))), {"998"})
            plan = data / "plan.json"
            member, columns = layout.LAYOUT["L"]
            plan.write_text(json.dumps({"date_format": layout.DATE_FORMAT, "games": {"L": {
                "member": member, "mapping": columns | {"period": "abstract"}}}}), "utf-8")
            code, out, _ = run_update(data, self.site(), "--years", "998",
                                      "--import-plan", str(plan))
            self.assertEqual((code, json.loads(failed.read_text("utf-8"))), (0, {}))

    def test_unexpected_error_withholds_details(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(update, "import_csv", side_effect=KeyError("SECRET123")):
            code, out, err = run_update(Path(tmp), self.site())
            self.assertEqual(code, 4)
            self.assertNotIn("SECRET123", out + err)

    def test_nas_snapshots_after_a_partial_import(self) -> None:
        env = {"LOTTO_CODE_SHA": "a" * 40, "LOTTO_CODE_DIGEST": nas_run.code_digest(ROOT),
               "LOTTO_DATA_DIR": "/abstract"}
        for codes, expected, calls in (((4, 0), 4, 2), ((4, 1), 1, 2), ((1,), 1, 1)):
            seen: list[str] = []

            def run(command: list[str], timeout: float) -> SimpleNamespace:
                seen.append(command[6])
                return SimpleNamespace(returncode=codes[len(seen) - 1])

            with self.subTest(codes=codes):
                self.assertEqual(nas_run.run_once(env, ROOT, run), expected)
                self.assertEqual(seen, ["update", "snapshot"][:calls])


class RetryAfterTest(unittest.TestCase):
    NOW = datetime(2000, 1, 1, tzinfo=due.timezone.utc)

    def test_header_forms(self) -> None:
        def parse(value: str | None) -> float | None:
            return fetch.parse_retry_after(value, self.NOW)

        self.assertIsNone(parse(None))
        self.assertEqual(parse(" 86400 "), 86400.0)
        self.assertEqual(parse("Sat, 01 Jan 2000 02:00:00 GMT"), 7200.0)
        self.assertEqual(parse("Fri, 31 Dec 1999 00:00:00 GMT"), 0.0)
        for bad in ("", "soon", "-1", "1.5", "9" * 5000):
            with self.subTest(bad=bad[:10]):
                self.assertEqual(parse(bad), float("inf"))

    def test_fetcher_keeps_the_requested_wait(self) -> None:
        later = "Fri, 01 Jan 2100 00:00:00 GMT"
        for header, low in (("86400", 86400), (later, 10 ** 8), ("soon", 10 ** 8), ("30", 30)):
            def opener(url: str, timeout: float, header: str = header) -> None:
                raise urllib.error.HTTPError(url, 503, "x", {"Retry-After": header}, None)

            fetcher = fetch.Fetcher(opener=opener, attempts=1, sleep=lambda s: None)
            with self.subTest(header=header), self.assertRaises(fetch.FetchError) as caught:
                fetcher.get(fetch.INDEX_URL)
            self.assertEqual(caught.exception.status, 503)
            self.assertGreaterEqual(caught.exception.retry_after, low)

    def test_longer_than_the_retry_delay_is_not_retried(self) -> None:
        cases = ((86400.0, ("--retry-minutes", "60"), 2), (1800.0, ("--retry-minutes", "60"), 1),
                 (float("inf"), ("--retry-minutes", "60"), 2), (86400.0, (), 1))
        for place in ("robots.txt", ".zip"):
            for wait, extra, code in cases:
                site = Site({}, fetch.FetchError("HTTP 503", 503, wait), fail_on=place)
                with self.subTest(place=place, wait=wait, extra=extra), \
                        tempfile.TemporaryDirectory() as tmp:
                    self.assertEqual(run_update(Path(tmp), site, *extra)[0], code)
                    status = "wait_requested" if code == 2 else "failed"
                    self.assertEqual(log_entries(Path(tmp))[-1]["status"], status)

    def test_nas_stops_after_one_request_set(self) -> None:
        """The scheduler and the real CLI together, with a server asking for a day."""
        site = Site({}, fetch.FetchError("HTTP 503", 503, 86400.0), fail_on="robots.txt")
        sleeps: list[float] = []
        with tempfile.TemporaryDirectory() as tmp:
            env = {"LOTTO_CODE_SHA": "a" * 40, "LOTTO_CODE_DIGEST": nas_run.code_digest(ROOT),
                   "LOTTO_DRAW_TIME": "20:30", "LOTTO_DATA_DIR": tmp}

            def run(command: list[str], timeout: float) -> SimpleNamespace:
                with mock.patch.object(data_cli, "Fetcher", return_value=site), \
                        contextlib.redirect_stderr(io.StringIO()):
                    return SimpleNamespace(returncode=data_cli.main(command[4:]))

            code = nas_run.run_scheduled(env, ROOT, run, sleeps.append,
                                         lambda: at("2000-01-11", "00:30"))
        self.assertEqual((code, sleeps, len(site.calls)), (2, [], 2))  # index, robots


class YearIndexTest(unittest.TestCase):
    """The shape is the agency's real answer (T-72); links and years are abstract."""

    def answer(self, year: object = 1000, url: str = f"{BASE}3000.zip") -> dict:
        return {"sYear": year, "fName": "x", "dUrl": url, "pOrgNo": "x", "gameType": "a bank  "}

    def test_link_of_the_asked_year(self) -> None:
        def parse(*records: object) -> str | None:
            return index.parse_year_link(json.dumps(records).encode(), 1000)

        self.assertEqual(parse(self.answer()), f"{BASE}3000.zip")
        self.assertEqual(parse(self.answer("1000"), self.answer(999, "x")), f"{BASE}3000.zip")
        self.assertIsNone(parse())
        self.assertIsNone(parse(self.answer(999)))
        for bad in (self.answer(url="https://example.org/3000.zip"), self.answer(url="")):
            with self.assertRaises(fetch.AccessDenied):
                parse(bad)
        for raw in (b"<html>", b"{}", b"[1]", b"\xff"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                index.parse_year_link(raw, 1000)
        with self.assertRaisesRegex(ValueError, "2 different"):
            parse(self.answer(), self.answer(url=f"{BASE}2999.zip"))


class NewYearTest(unittest.TestCase):
    """The platform lists 998 and 999 only; the clock is in January of year 1000."""

    URL = fetch.YEAR_INDEX_URL.format(year=1000)

    def run_at(self, data: Path, site: Site, day: str = "2911-01-05", *extra: str) -> dict:
        with mock.patch.object(update, "_now", lambda: at(day)):
            code, out, err = run_update(data, site, *extra)
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def site(self, answer: bytes | Exception, robots: Exception | None = None) -> Site:
        site = Site({"998": official_zip("998"),
                     "999": official_zip("999"),
                     "000": official_zip("1000")})
        plain = site.get

        def get(url: str) -> bytes:
            asked = {self.URL: answer, "https://gaze.nta.gov.tw/robots.txt": robots or b""}
            if url not in asked:
                return plain(url)
            site.calls.append(url)
            if isinstance(asked[url], Exception):
                raise asked[url]
            return asked[url]

        site.get = get
        return site

    def test_the_agency_supplies_the_new_year(self) -> None:
        answer = json.dumps([YearIndexTest().answer()]).encode()
        with tempfile.TemporaryDirectory() as tmp:
            site = self.site(answer)
            result = self.run_at(Path(tmp), site)
            self.assertEqual(result["new_year"], "1000: listed")
            self.assertEqual(site.zips(), ["3000.zip", "2999.zip", "2998.zip"])
            self.assertEqual(result["import"]["failures"], [])
            again = self.site(answer)
            self.run_at(Path(tmp), again, "2911-06-01")
            self.assertEqual(again.zips(), ["3000.zip"])

    def test_without_an_answer_the_known_years_still_come_in(self) -> None:
        refused = fetch.AccessDenied("HTTP 403")
        refused.__cause__ = urllib.error.HTTPError(self.URL, 403, "x", {}, None)
        reset = fetch.FetchError("reset")
        for site, held in ((self.site(reset), False), (self.site(b"", robots=reset), False),
                           (self.site(b"<html>"), False), (self.site(b"[]"), False),
                           (self.site(refused), True), (self.site(b"", robots=refused), True)):
            with self.subTest(calls=site.calls), tempfile.TemporaryDirectory() as tmp:
                result = self.run_at(Path(tmp), site)
                self.assertTrue(result["new_year"].startswith("1000: "))
                self.assertEqual(site.zips(), ["2999.zip", "2998.zip"])
                self.assertEqual((Path(tmp) / update.HOLD_FILE).exists(), held)

    def test_a_refusal_is_kept_when_the_other_site_fails_too(self) -> None:
        refused = fetch.AccessDenied("HTTP 403")
        refused.__cause__ = urllib.error.HTTPError(self.URL, 403, "x", {}, None)
        week = 7 * 86400.0
        for wait, least in ((None, 3600.0), (60.0, 3600.0), (week, week)):
            with self.subTest(wait=wait), tempfile.TemporaryDirectory() as tmp:
                site = self.site(refused)
                site.error, site.fail_on = fetch.FetchError("HTTP 503", 503, wait), "robots.txt"
                with mock.patch.object(update, "_now", lambda: at("2911-01-05")):
                    self.assertNotEqual(run_update(Path(tmp), site)[0], 0)
                    again = self.site(refused)
                    self.assertEqual(run_update(Path(tmp), again)[0], 2)
                self.assertEqual(again.calls, [])  # neither site is asked again
                until = json.loads((Path(tmp) / update.HOLD_FILE).read_text("utf-8"))["until"]
                self.assertGreaterEqual(until - at("2911-01-05").timestamp(), least)

    def test_probe_reports_the_agency_without_saving(self) -> None:
        year = datetime.now(due.TAIPEI).year - 1911
        good = json.dumps([YearIndexTest().answer(year)]).encode()
        for answer, code, words in ((good, 0, f"OK, {year} listed"), (b"[]", 0, "not listed"),
                                    (b"<html>", 1, "FAILED"), (fetch.AccessDenied("no"), 2, "DENIED")):
            asked: list[str] = []

            def get(url: str, answer: object = answer) -> bytes:
                asked.append(url)
                if "D423F" in url and isinstance(answer, Exception):
                    raise answer
                return answer if "D423F" in url else b""

            with self.subTest(words=words), mock.patch.object(
                    data_cli, "Fetcher", return_value=SimpleNamespace(
                        get=get, min_interval=0.0, timeout=30.0)):
                got = quiet("probe")
                self.assertEqual(got[0], code)
                self.assertIn(words, got[1])
                self.assertEqual([u.rsplit("/", 1)[1][:10] for u in asked],
                                 ["72921", "robots.txt", "D423F?syea"])

    def test_the_slow_agency_gets_more_time_and_only_the_agency(self) -> None:
        waits = []

        def opener(url: str, timeout: float):  # type: ignore[no-untyped-def]
            waits.append((url.rsplit("/", 1)[1][:10], timeout))
            if "D423F" in url:
                raise TimeoutError("The read operation timed out")
            raise urllib.error.HTTPError(url, 404, "none", {}, None)

        fetcher = fetch.Fetcher(opener=opener, sleep=lambda s: None, attempts=2)
        with self.assertRaisesRegex(
                fetch.FetchError, "at gaze.nta.gov.tw/ntaOpenApi/restful/D423F, last: Timeout"):
            update.ask_agency(fetcher, 115)
        self.assertEqual(waits, [("robots.txt", update.AGENCY_TIMEOUT)]
                         + [("D423F?syea", update.AGENCY_TIMEOUT)] * 2)
        self.assertEqual(fetcher.timeout, 30.0)
        self.assertGreater(update.AGENCY_TIMEOUT, fetcher.timeout)

    def test_robots_rules_of_the_agency_are_obeyed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            site = self.site(b"[]")
            with mock.patch.object(update, "robots_rules", return_value=SimpleNamespace(
                    crawl_delay=0.0, can_fetch=lambda url: False)):
                result = self.run_at(Path(tmp), site)
            self.assertIn("disallows", result["new_year"])
            self.assertNotIn(self.URL, site.calls)

    def test_asked_only_when_needed(self) -> None:
        for day, extra in (("2910-12-31", ()), ("2911-01-05", ("--years", "999"))):
            with self.subTest(day=day), tempfile.TemporaryDirectory() as tmp:
                site = self.site(b"[]")
                self.assertNotIn("new_year", self.run_at(Path(tmp), site, day, *extra))
                self.assertFalse([u for u in site.calls if "gaze" in u])

    def test_old_year_is_fetched_until_its_last_draw_is_in(self) -> None:
        """Super Lotto has no official year end; its last weekday of 2026 is Thursday 31."""
        def refetched(day: str, *stored: str) -> set[int]:
            dates = [date.fromisoformat(d) for d in stored]
            with mock.patch.object(update, "_now", lambda: at(day)), \
                    mock.patch.object(update, "stored_dates", lambda data, game: dates), \
                    tempfile.TemporaryDirectory() as tmp:
                return update._unfinished_year(Path(tmp), 116)

        ends = ("2026-12-29", "2026-12-31")
        self.assertEqual(refetched("2027-01-02", "2026-12-28", "2026-12-29"), {115})
        self.assertEqual(refetched("2027-01-02", *ends), set())
        self.assertEqual(refetched("2027-03-01", "2026-12-28"), set())  # not for ever
        with tempfile.TemporaryDirectory() as tmp:
            self.run_at(Path(tmp), self.site(b"[]"), "2910-06-01")
            for years, expected in (({998}, ["2999.zip", "2998.zip"]), (set(), ["2999.zip"])):
                site = self.site(b"[]")
                with mock.patch.object(update, "_unfinished_year", return_value=years):
                    self.run_at(Path(tmp), site, "2910-06-01")
                self.assertEqual(site.zips(), expected)


class Reply(io.BytesIO):
    def __init__(self, body: bytes) -> None:
        super().__init__(body)
        self.headers = {"Content-Length": str(len(body))}


class Server:
    """A fake opener under the real Fetcher; ``fail_on`` picks which URLs answer ``status``."""

    def __init__(self, status: int = 200, retry_after: str | None = None,
                 fail_on: str = "") -> None:
        self.status, self.retry_after, self.fail_on = status, retry_after, fail_on
        self.site = Site({"998": official_zip("998"),
                          "999": official_zip("999")})
        self.calls: list[str] = []

    def open(self, url: str, timeout: float) -> Reply:
        self.calls.append(url)
        if self.status != 200 and self.fail_on in url:
            headers = {} if self.retry_after is None else {"Retry-After": self.retry_after}
            raise urllib.error.HTTPError(url, self.status, "x", headers, None)
        # An empty robots.txt is refused by the fetcher, so send a comment.
        return Reply(b"# x\n" if url.endswith("robots.txt") else self.site.get(url))

    def wake(self, data: Path, now: datetime) -> tuple[int, int]:
        """One ``update`` command (a new process in real life): exit code, requests."""
        before = len(self.calls)
        fetcher = fetch.Fetcher(opener=self.open, sleep=lambda s: None, attempts=1)
        with mock.patch.object(update, "_now", lambda: now):
            code = run_update(data, fetcher, "--retry-minutes", "60")[0]
        return code, len(self.calls) - before


class RequestHoldTest(unittest.TestCase):
    """2000-01: Mon 10 (P) and Tue 11 (L) fall due Tue 11 and Wed 12 at 00:30."""

    def test_403_waits_for_the_next_period_across_restarts(self) -> None:
        for place in ("qc_download", "robots.txt", "2999.zip", "2998.zip"):
            with self.subTest(place=place), tempfile.TemporaryDirectory() as tmp:
                data, server = Path(tmp), Server(403, fail_on=place)
                self.assertEqual(server.wake(data, at("2000-01-12", "00:30"))[0], 2)
                self.assertIn(place, server.calls[-1])  # nothing after the refusal
                for day, clock in (("2000-01-12", "00:31"), ("2000-01-13", "00:30"),
                                   ("2000-01-14", "00:29")):
                    self.assertEqual(server.wake(data, at(day, clock)), (2, 0))
                    self.assertEqual(log_entries(data)[-1]["status"], "denied")
                    self.assertIn("on hold", log_entries(data)[-1]["detail"])
                server.status = 200  # Thursday's Super Lotto draw is a new period
                code, requests = server.wake(data, at("2000-01-14", "00:30"))
                self.assertEqual(code, 0)
                self.assertGreater(requests, 0)

    def test_every_refusal_status_holds_like_a_403(self) -> None:
        for status in (401, 451):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as tmp:
                data, server = Path(tmp), Server(status, fail_on="robots.txt")
                server.wake(data, at("2000-01-12", "00:30"))
                server.status = 200
                self.assertEqual(server.wake(data, at("2000-01-13", "00:30")), (2, 0))
                self.assertEqual(server.wake(data, at("2000-01-14", "00:30"))[0], 0)

    def test_a_long_retry_after_is_waited_out_in_full(self) -> None:
        start, days = at("2000-01-12", "00:30"), 3 * 86400
        for status in (429, 503, 403):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as tmp:
                data, server = Path(tmp), Server(status, str(days), fail_on="robots.txt")
                server.wake(data, start)
                server.status = 200
                for wait in (60, 86400, 2 * 86400, days - 1):
                    self.assertEqual(server.wake(data, start + timedelta(seconds=wait)), (2, 0))
                self.assertEqual(server.wake(data, start + timedelta(seconds=days))[0], 0)

    def test_a_retry_after_shorter_than_the_period_keeps_the_403_hold(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data, server = Path(tmp), Server(403, "60")
            server.wake(data, at("2000-01-12", "00:30"))
            self.assertEqual(server.wake(data, at("2000-01-13", "00:30")), (2, 0))

    def test_unreadable_wait_holds_and_other_failures_do_not(self) -> None:
        for status, header, held in ((503, "soon", True), (503, None, False),
                                     (429, None, False), (404, None, False)):
            with self.subTest(status=status, header=header), \
                    tempfile.TemporaryDirectory() as tmp:
                data, server = Path(tmp), Server(status, header, fail_on="qc_download")
                server.wake(data, at("2000-01-12", "00:30"))
                requests = server.wake(data, at("2000-01-13", "00:30"))[1]
                self.assertEqual(requests, 0 if held else 1)

    def test_added_draw_and_nas_settings_set_the_next_period(self) -> None:
        for settings, added, last_held, free in (
                ({}, ["2000-01-12"], "00:29", ("2000-01-13", "00:30")),
                ({"LOTTO_DELAY_HOURS": "6"}, [], "02:29", ("2000-01-14", "02:30"))):
            with self.subTest(settings=settings), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.dict("os.environ", settings):
                data, server = Path(tmp), Server(403)
                (data / routine.EXCEPTIONS_FILE).write_text(
                    json.dumps({"L": {"added": added}}), "utf-8")
                server.wake(data, at("2000-01-12", "03:00"))
                self.assertEqual(server.wake(data, at(free[0], last_held)), (2, 0))
                self.assertEqual(server.wake(data, at(*free))[1], 1)

    def test_bad_exceptions_file_does_not_lose_the_hold(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data, server = Path(tmp), Server(403)
            (data / routine.EXCEPTIONS_FILE).write_text("[", "utf-8")
            server.wake(data, at("2000-01-12", "00:30"))
            self.assertEqual(server.wake(data, at("2000-01-13", "00:30")), (2, 0))

    def test_unreadable_hold_file_requests_nothing(self) -> None:
        for bad in ("", "[1]", "{}", '{"until": "x"}', '{"until": 1e30}'):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as tmp:
                data, server = Path(tmp), Server()
                (data / update.HOLD_FILE).write_text(bad, "utf-8")
                self.assertEqual(server.wake(data, at("2000-01-12")), (2, 0))

    def test_scheduled_wakes_after_a_403(self) -> None:
        """The scheduler and the real CLI: one request per period, none in between."""
        server = Server(403)
        per_wake: list[int] = []
        with tempfile.TemporaryDirectory() as tmp:
            env = {"LOTTO_CODE_SHA": "a" * 40, "LOTTO_CODE_DIGEST": nas_run.code_digest(ROOT),
                   "LOTTO_DATA_DIR": tmp}
            for n in range(7):  # Wed 12 .. Tue 18, the daily 00:30 wake
                now = at("2000-01-12", "00:30") + timedelta(n)

                def run(command: list[str], timeout: float,
                        now: datetime = now) -> SimpleNamespace:
                    if command[6] == "due":
                        return SimpleNamespace(returncode=3)
                    with contextlib.redirect_stdout(io.StringIO()):
                        return SimpleNamespace(returncode=server.wake(Path(tmp), now)[0])

                before = len(server.calls)
                code = nas_run.run_scheduled(env, ROOT, run, self.fail, lambda: now)
                self.assertEqual(code, 2)
                per_wake.append(len(server.calls) - before)
        self.assertEqual(per_wake, [1, 0, 1, 1, 0, 0, 1])  # Wed, Fri, Sat, Tue


class FixedScheduleTest(unittest.TestCase):
    """D-049: the Owner's routine days, apart from official verification."""

    def test_update_moments_are_those_of_the_ruling(self) -> None:
        nothing = DrawCalendar("abstract")  # judges no day, so only the setting applies
        week = [date(2000, 1, 10) + timedelta(n) for n in range(7)]  # Monday first
        for game, updates in (("L", [2, 5]), ("P", [1, 4])):  # Wed Sat / Tue Fri
            draws = [d for d in week if routine.expects_draw(game, nothing, d,
                                                             routine.Exceptions())]
            moments = [due.due_at(d, routine.DRAW_TIME, routine.DELAY_HOURS) for d in draws]
            self.assertEqual([m.weekday() for m in moments], updates)
            self.assertEqual({(m.hour, m.minute, m.utcoffset()) for m in moments},
                             {(0, 30, timedelta(hours=8))})

    def test_a_week_of_daily_wakes_fetches_on_four_days(self) -> None:
        nothing = DrawCalendar("abstract")
        fetched = set()
        for n in range(7):
            now = at("2000-01-17", "00:30") + timedelta(n)
            for game in ("L", "P"):
                expects = lambda d, g=game: routine.expects_draw(g, nothing, d,
                                                                 routine.Exceptions())
                stored = [d for d in (date(2000, 1, 1) + timedelta(i) for i in range(30))
                          if expects(d) and d < now.date() - timedelta(1)]
                if due.overdue(nothing, stored, now, "20:30", 4.0, expects=expects).overdue:
                    fetched.add(now.weekday())
        self.assertEqual(fetched, {1, 2, 4, 5})  # Tue Wed Fri Sat

    def test_official_calendar_outranks_the_setting(self) -> None:
        calendar = mondays(added=frozenset({date(2000, 1, 12)}),
                           cancelled=frozenset({date(2000, 1, 17)}))
        days = [date(2000, 1, n) for n in (10, 11, 12, 17)]  # Tue 11 is routine for L
        self.assertEqual([routine.expects_draw("L", calendar, d, routine.Exceptions())
                          for d in days], [True, False, True, False])

    def test_the_setting_does_not_verify_any_date(self) -> None:
        self.assertIsNone(schedule.CALENDARS["P"].is_draw_day(date(2025, 1, 6)))
        self.assertEqual(nas_run.DRAW_TIME, routine.DRAW_TIME)

    def test_hand_entered_postponement_and_bad_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            path = data / routine.EXCEPTIONS_FILE
            path.write_text(json.dumps({"P": {"cancelled": ["2025-01-06"],
                                              "added": ["2025-01-07"]}}), "utf-8")
            out = due.report(data, at("2025-01-08", "00:30"), "20:30", 4.0)
            self.assertEqual(out["P"]["overdue"][-2:], ["2025-01-02", "2025-01-07"])
            self.assertTrue(out["P"]["retry_useful"])
            for bad in ("[", "[1]", '{"X": {}}', '{"P": {"add": []}}', '{"P": 1}',
                        '{"P": {"added": "2025-01-07"}}', '{"P": {"added": [1]}}',
                        '{"P": {"added": ["2025-01-07"], "cancelled": ["2025-01-07"]}}'):
                path.write_text(bad, "utf-8")
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    routine.load_exceptions(data)
                self.assertEqual(quiet("--data-dir", tmp, "due")[0], 1)

    def test_status_reports_failures_and_late_draws(self) -> None:
        def status(data: Path, late: bool) -> tuple[int, list[str]]:
            found = {"L": {"late": late}, "P": {"late": False}}
            with mock.patch.object(due, "report", return_value=found):
                code, out = quiet("--data-dir", str(data), "status")
            return code, json.loads(out)["problems"]

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            self.assertEqual(status(data, False), (1, ["never_ran"]))
            update.log_run(data, "ok", {})
            self.assertEqual(status(data, False), (0, []))
            self.assertEqual(status(data, True), (1, ["stale_L"]))
            update.log_run(data, "denied", "HTTP 403")
            self.assertEqual(status(data, False), (1, ["last_run_denied"]))
            (data / "update_log.jsonl").write_text("{broken\n", "utf-8")
            self.assertEqual(status(data, False), (1, ["last_run_unreadable"]))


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
        # Not verified officially: expected by the Owner's Mon/Thu setting, and marked so.
        self.assertEqual(out["P"]["status"], ["NO_DATA", "STALE", "SCHEDULE_UNVERIFIED"])
        self.assertEqual(out["P"]["overdue"][-1], "2025-01-06")
        self.assertEqual(out["P"]["overdue_by_owner_setting"], out["P"]["overdue"])
        self.assertEqual(out["L"]["overdue_by_owner_setting"], [])

    def test_cli_exit_code(self) -> None:
        for useful, missing, waiting, expected in (
                (True, ["x"], [], 3), (False, ["x"], [], 5), (False, [], ["x"], 5), (False, [], [], 0)):
            found = {"L": {"retry_useful": useful, "overdue": missing, "awaiting_yearly": waiting}}
            with mock.patch.object(due, "report", return_value=found), \
                    tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(quiet("--data-dir", tmp, "due", "--draw-time", "20:30")[0],
                                 expected)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(quiet("--data-dir", tmp, "due", "--draw-time", "x")[0], 1)


class RetryTest(unittest.TestCase):
    def schedule(self, updates: list[object], due_codes: list[int], start: str = "00:30",
                 gate: int = 3, **settings: str) -> tuple[int, int, list[float]]:
        env = {"LOTTO_CODE_SHA": "a" * 40, "LOTTO_CODE_DIGEST": nas_run.code_digest(ROOT),
               "LOTTO_DRAW_TIME": "20:30", "LOTTO_DATA_DIR": "/abstract", **settings}
        now, sleeps, count = [at("2000-01-11", start)], [], {"update": 0, "due": 0}
        due_codes = [gate, *due_codes]  # the first check decides whether to run at all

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

    def test_runs_only_when_something_is_due_or_the_check_fails(self) -> None:
        self.assertEqual(self.schedule([0], [0], gate=0), (0, 0, []))  # no request at all
        self.assertEqual(self.schedule([0], [0], gate=5), (0, 1, []))  # catch-up, no retry
        self.assertEqual(self.schedule([0], [0], gate=1), (0, 1, []))  # cannot tell: run

    def test_wrong_code_is_reported_even_when_nothing_is_due(self) -> None:
        for settings in ({"LOTTO_CODE_DIGEST": "0" * 64}, {"LOTTO_CODE_SHA": "abc"}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                self.schedule([0], [0], gate=0, **settings)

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

    def test_guard_counts_every_command_timeout(self) -> None:
        """Each command takes its whole timeout: a started retry must still finish in time."""
        for start, attempts_expected in (("20:10", 1), ("19:50", 2)):
            now, count = [at("2000-01-11", start)], [0]
            env = {"LOTTO_CODE_SHA": "a" * 40, "LOTTO_CODE_DIGEST": nas_run.code_digest(ROOT),
                   "LOTTO_DRAW_TIME": "20:30", "LOTTO_DATA_DIR": "/abstract"}

            def run(command: list[str], timeout: float) -> SimpleNamespace:
                now[0] += timedelta(seconds=timeout)
                name = command[6]
                count[0] += name == "update"
                return SimpleNamespace(returncode=3 if name == "due" else 0)

            def sleep(seconds: float) -> None:
                now[0] += timedelta(seconds=seconds)

            with self.subTest(start=start), contextlib.redirect_stdout(io.StringIO()):
                nas_run.run_scheduled(env, ROOT, run, sleep, lambda: now[0])
                self.assertEqual(count[0], attempts_expected)
                self.assertLess(now[0], at("2000-01-12", "00:30"))

    def test_settings_have_hard_limits(self) -> None:
        for settings in ({"LOTTO_RETRY_MAX": "7"}, {"LOTTO_RETRY_MAX": "-1"},
                         {"LOTTO_RETRY_MINUTES": "1"}, {"LOTTO_RETRY_MINUTES": "nan"},
                         {"LOTTO_DRAW_TIME": ""}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                self.schedule([0], [0], **settings)


if __name__ == "__main__":
    unittest.main()

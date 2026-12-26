"""Data pipeline tests.

Every input here is an ABSTRACT TEST VALUE (periods 999..., sources
"abstract-test"). None of it is a draw record; none is written to data/.
"""
from __future__ import annotations

import contextlib
import http.client
import io
import json
import re
import sys
import tempfile
import unittest
import urllib.error
import zipfile
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools"))

import pandas as pd  # noqa: E402

import check_repo  # noqa: E402
import data_cli  # noqa: E402

from lotto_studio.data import (  # noqa: E402
    archive, download, draws, fetch, index, quality, robots, schedule, store, update)

COLS = ("period", "draw_date", *draws.MAIN, "extra")
MAPPING = {c: c for c in COLS}


def setUpModule() -> None:
    """These tests are about the yearly files; the daily page has test_data_daily."""
    patch = mock.patch.dict(quality.SOURCES, {"ctbc:result-page": quality.Source(True, True)})
    patch.start()
    unittest.addModuleCleanup(patch.stop)


def table(*rows: tuple[str, ...]) -> pd.DataFrame:
    return pd.DataFrame(list(rows), columns=list(COLS), dtype="string")


def row(seq: int, numbers=("6", "5", "4", "3", "2", "1"), extra="7") -> tuple[str, ...]:
    day = date(2000, 1, 1) + timedelta(days=seq - 1)  # one abstract date per period
    return (f"999{seq:06d}", day.isoformat(), *numbers, extra)


OK_SOURCES = {"abstract-test": quality.Source(official=True, analysis_confirmed=True),
              "abstract-other": quality.Source(official=False, analysis_confirmed=True)}


def report(frame: pd.DataFrame, **kwargs: object) -> dict[str, object]:
    kwargs.setdefault("sources", OK_SOURCES)
    return quality.assess(frame, **kwargs)[1]  # type: ignore[arg-type]


def canonical(*rows: tuple[str, ...], game: str = "L") -> pd.DataFrame:
    return draws.normalise(table(*rows), game, MAPPING, "%Y-%m-%d",
                           "abstract-test", "2000-01-02T00:00:00Z")


class DrawTest(unittest.TestCase):
    def test_sorted_and_hash_round_trip(self) -> None:
        frame = canonical(row(1))
        self.assertEqual(list(frame.loc[0, list(draws.MAIN)]), [1, 2, 3, 4, 5, 6])
        back = draws.load_canonical(frame.to_csv(index=False).encode())
        self.assertEqual(back.loc[0, "content_sha256"], frame.loc[0, "content_sha256"])

    def test_invalid_rows_reject_whole_import(self) -> None:
        bad = (
            row(1, numbers=("1", "1", "2", "3", "4", "5")),
            row(1, numbers=("", "2", "3", "4", "5", "6")),
            row(1, numbers=("0", "2", "3", "4", "5", "6")),
            row(1, numbers=("1.5", "2", "3", "4", "5", "6")),
            row(1, numbers=("50", "2", "3", "4", "5", "6")),
            row(1, extra="6"),
            row(1, extra="x"),
        )
        for case in bad:
            with self.subTest(case=case), self.assertRaises(draws.DataError):
                canonical(row(2), case)

    def test_second_zone_rules_and_missing_extra(self) -> None:
        self.assertEqual(canonical(row(1, extra="6"), game="P").loc[0, "extra"], 6)
        with self.assertRaises(draws.DataError):
            canonical(row(1, extra="9"), game="P")
        frame = canonical(row(1, extra=""))
        self.assertTrue(pd.isna(frame.loc[0, "extra"]))  # never zero-filled
        self.assertEqual(report(frame)["missing_extra"], 1)

    def test_no_default_mapping(self) -> None:
        with self.assertRaises(draws.DataError):
            draws.normalise(table(row(1)), "L", {}, "%Y-%m-%d", "abstract-test", "t")

    def test_roc_date_and_health_status(self) -> None:
        frame = draws.normalise(table(("abc", "089/01/01", *row(1)[2:])), "L", MAPPING,
                                "ROC", "abstract-test", "t")
        self.assertEqual(frame.loc[0, "draw_date"], "2000-01-01")
        self.assertEqual(report(frame)["status"], ["STALE", "GAP_UNVERIFIED"])

    def test_gaps(self) -> None:
        self.assertEqual(draws.missing_periods(canonical(row(1), row(3))["period"]),
                         ["999000002"])
        self.assertIsNone(draws.missing_periods(pd.Series(["abc"])))


class IndexTest(unittest.TestCase):
    def test_hosts_classified(self) -> None:
        header = ",".join(index.COLUMNS)
        raw = (f"{header}\nx,a,https://gaze.nta.gov.tw/a,x,x\n"
               "x,b,https://example.invalid/b,x,x\nx,c,http://gaze.nta.gov.tw/c,x,x\n")
        self.assertEqual(list(index.parse_index(raw.encode())["downloadable"]),
                         [True, False, False])

    def test_json_copy(self) -> None:
        item = dict.fromkeys(index.COLUMNS, "x") | {"下載連結": "https://example.invalid/a.zip"}
        frame = index.parse_index(json.dumps([item]).encode("utf-8-sig"))
        self.assertEqual(list(frame["downloadable"]), [False])
        for bad in (b"[]", b"[1]", b'[{"a":"1"}]', b"[{", json.dumps([item, {}]).encode(),
                    json.dumps([item | {"下載連結": None}]).encode()):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                index.parse_index(bad)

    def test_bad_input(self) -> None:
        for raw in (b"", b"a,b\n1,2\n", "年度".encode("big5")):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                index.parse_index(raw)


class FetchTest(unittest.TestCase):
    def run_get(self, error: Exception) -> tuple[list[str], list[float]]:
        calls: list[str] = []
        waits: list[float] = []

        def opener(url: str, timeout: float):  # type: ignore[no-untyped-def]
            calls.append(url)
            raise error

        fetcher = fetch.Fetcher(opener=opener, sleep=waits.append, clock=lambda: 0.0,
                                min_interval=0.0)
        with self.assertRaises(fetch.FetchError):
            fetcher.get(fetch.INDEX_URL)
        return calls, waits

    def test_403_stops_after_one_call(self) -> None:
        calls, _ = self.run_get(urllib.error.HTTPError(fetch.INDEX_URL, 403, "no", {}, None))
        self.assertEqual(len(calls), 1)

    def test_reset_backs_off_and_gives_up(self) -> None:
        calls, waits = self.run_get(ConnectionResetError("abstract"))
        self.assertEqual((len(calls), waits), (3, [2.0, 4.0]))

    def test_unauthorised_hosts(self) -> None:
        for url in ("https://www.taiwanlottery.com/x", "http://data.gov.tw/x"):
            with self.subTest(url=url), self.assertRaises(fetch.AccessDenied):
                fetch.check_url(url)


def wire(headers: str, body: bytes) -> http.client.HTTPResponse:
    """A real HTTPResponse over abstract bytes, then end of stream."""

    class Socket:
        def makefile(self, mode: str) -> io.BytesIO:
            return io.BytesIO(f"HTTP/1.1 200 OK\r\n{headers}\r\n\r\n".encode() + body)

    response = http.client.HTTPResponse(Socket())  # type: ignore[arg-type]
    response.begin()
    return response


class CompletenessTest(unittest.TestCase):
    CUT = (
        ("Content-Length: 1000", b"abstract"),
        ("Content-Length: 1000", b""),
        ("Transfer-Encoding: chunked", b"64\r\nabstract"),
        ("Transfer-Encoding: chunked", b"8\r\nabstract\r\n"),  # no last chunk
    )

    def fetcher(self, headers: str, body: bytes, calls: list[str]) -> fetch.Fetcher:
        def opener(url: str, timeout: float) -> http.client.HTTPResponse:
            calls.append(url)
            return wire(headers, body)

        return fetch.Fetcher(opener=opener, sleep=lambda s: None, clock=lambda: 0.0,
                             min_interval=0.0)

    def test_truncated_is_retried_then_fails(self) -> None:
        for headers, body in self.CUT:
            calls: list[str] = []
            with self.subTest(headers=headers, body=body), self.assertRaises(fetch.FetchError):
                self.fetcher(headers, body, calls).get(fetch.INDEX_URL)
            self.assertEqual(len(calls), 3)

    def test_complete_bodies_pass(self) -> None:
        for headers, body in (("Content-Length: 8", b"abstract"),
                              ("Transfer-Encoding: chunked", b"8\r\nabstract\r\n0\r\n\r\n")):
            with self.subTest(headers=headers):
                self.assertEqual(self.fetcher(headers, body, []).get(fetch.INDEX_URL), b"abstract")

    def test_unverifiable_length_fails(self) -> None:
        for headers in ("Connection: close", "Content-Length: x"):
            with self.subTest(headers=headers), self.assertRaises(fetch.FetchError):
                self.fetcher(headers, b"abstract", []).get(fetch.INDEX_URL)

    def test_truncated_index_writes_nothing(self) -> None:
        # The cut body is itself a parseable index: parsing alone would not catch it.
        body = (",".join(index.COLUMNS) + "\nx,a,https://gaze.nta.gov.tw/a,x,x\n").encode()
        fetcher = self.fetcher("Content-Length: 1000", body, [])
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(data_cli, "Fetcher", lambda: fetcher), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(data_cli.main(["--data-dir", tmp, "index"]), 1)
            self.assertEqual([p.name for p in Path(tmp).iterdir()], [".lock"])


class GapTest(unittest.TestCase):
    def test_leading_gap(self) -> None:
        frame = canonical(row(3), row(4))
        unknown = report(frame)
        self.assertEqual(unknown["missing"], [])
        self.assertIn("GAP_UNVERIFIED", unknown["status"])
        known = report(frame, first_period="999000001")
        self.assertEqual(known["missing"], ["999000001", "999000002"])
        self.assertEqual(known["status"], ["STALE", "GAP"])

    def test_launch_period_need_not_be_sequence_one(self) -> None:
        frame = canonical(row(3), row(4))
        self.assertEqual(draws.missing_periods(frame["period"], "999000003"), [])
        self.assertEqual(draws.missing_periods(frame["period"], "998000002"),
                         ["998: whole year", "999000001", "999000002"])

    def test_bad_first_period_rejected(self) -> None:
        frame = canonical(row(3))
        for value in ("", "999", "999000000", "999000004"):
            with self.subTest(value=value), self.assertRaises(draws.DataError):
                draws.missing_periods(frame["period"], value)


class TransferEncodingTest(unittest.TestCase):
    def get(self, headers: str, body: bytes) -> bytes:
        return fetch.Fetcher(opener=lambda url, timeout: wire(headers, body),
                             sleep=lambda s: None, clock=lambda: 0.0,
                             min_interval=0.0).get(fetch.INDEX_URL)

    def test_exact_chunked_in_any_case(self) -> None:
        body = b"8\r\nabstract\r\n0\r\n\r\n"
        self.assertEqual(self.get("Transfer-Encoding: Chunked", body), b"abstract")

    def test_other_values_rejected_even_with_length(self) -> None:
        for value in ("gzip, chunked", "xchunked", "chunked, gzip", "identity", ""):
            headers = f"Transfer-Encoding: {value}\r\nContent-Length: 8"
            with self.subTest(value=value), self.assertRaises(fetch.FetchError):
                self.get(headers, b"abstract")


class DataDirTest(unittest.TestCase):
    def test_repository_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            (repo / "tests").mkdir(parents=True)
            for good in (repo / "data", repo / "data" / "x", Path(tmp) / "outside"):
                data_cli.check_data_dir(good, repo)
            (repo / "link").symlink_to(repo / "tests")
            (Path(tmp) / "back").symlink_to(repo / "tests")
            for bad in (repo, repo / "tests", repo / "datax", repo / "data" / ".." / "tests",
                        repo / "link", Path(tmp) / "back"):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    data_cli.check_data_dir(bad, repo)

    def test_cli_refuses_before_writing(self) -> None:
        target = ROOT / "tests" / "unit" / "abstract-refused"
        errors = io.StringIO()
        with mock.patch.object(data_cli, "Fetcher") as fetcher, \
                contextlib.redirect_stderr(errors):
            self.assertEqual(data_cli.main(["--data-dir", str(target), "index"]), 1)
        fetcher.assert_not_called()
        self.assertIn("--data-dir", errors.getvalue())
        self.assertFalse(target.exists())


def dated(period: str, day: str, extra: str = "7", source: str = "abstract-test"
          ) -> pd.DataFrame:
    values = (period, day, "1", "2", "3", "4", "5", "6", extra)
    return draws.normalise(table(values), "L", MAPPING, "%Y-%m-%d", source, "t")


def observed(*frames: pd.DataFrame) -> pd.DataFrame:
    log = None
    for frame in frames:
        log = quality.union(log, frame)
    return log


def calendar(end: date = date(2000, 12, 31), **kwargs: object) -> quality.DrawCalendar:
    """Abstract calendar: draws on Mondays (not a real schedule)."""
    rule = quality.ScheduleRule(date(1999, 1, 1), end, frozenset({0}),
                                "abstract-test", date(2000, 1, 1))
    return quality.DrawCalendar("abstract", (rule,), **kwargs)  # type: ignore[arg-type]


class QuarantineTest(unittest.TestCase):
    def test_reimport_is_idempotent(self) -> None:
        a = dated("999000001", "2000-01-03")
        self.assertEqual(len(observed(a, a)), 1)

    def test_conflict_is_isolated_and_stays_isolated(self) -> None:
        a, b = dated("999000001", "2000-01-03"), dated("999000002", "2000-01-10")
        changed = dated("999000001", "2000-01-03", extra="8")
        log = observed(a, b, changed, a)
        resolved, result = quality.assess(log, sources=OK_SOURCES)
        self.assertEqual(resolved.clean["period"].tolist(), ["999000002"])
        self.assertEqual(len(resolved.quarantine), 2)
        self.assertEqual(result["quarantined_periods"], ["999000001"])
        self.assertIn("CONFLICT", result["status"])

    def test_second_source_corroborates(self) -> None:
        a = dated("999000001", "2000-01-03")
        self.assertEqual(report(a)["single_source_rows"], 1)
        both = observed(a, dated("999000001", "2000-01-03", source="abstract-other"))
        self.assertEqual(report(both)["single_source_rows"], 0)

    def test_unofficial_or_unregistered_alone_is_blocked(self) -> None:
        for source in ("abstract-other", "abstract-unregistered"):
            with self.subTest(source=source):
                result = report(dated("999000001", "2000-01-03", source=source))
                self.assertEqual((result["verified_rows"], result["segments"]), (0, []))
                self.assertIn("BLOCKED", result["status"])

    def test_real_registry(self) -> None:
        source = quality.SOURCES[download.SOURCE_ID]
        self.assertTrue(source.analysis_confirmed)
        self.assertFalse(source.redistribution_confirmed)
        self.assertTrue(source.download_confirmed)
        for key in (download.SOURCE_ID, download.OWNER_SOURCE_ID):
            item = quality.SOURCES[key]
            self.assertFalse(item.redistribution_confirmed)
            self.assertFalse(item.rights_fully_verified)
            self.assertIn("D-031", item.basis)
            self.assertIn("授權未完全核實", item.basis)
        frame = dated("999000001", "2000-01-03", source="abstract-unregistered")
        self.assertEqual(quality.assess(frame)[1]["verified_rows"], 0)

    def test_two_periods_on_one_date(self) -> None:
        log = observed(dated("999000001", "2000-01-03"), dated("999000002", "2000-01-03"))
        result = report(log)
        self.assertEqual(result["integrity_errors"], ["999000001", "999000002"])
        self.assertEqual(result["verified_rows"], 0)


class BoundaryTest(unittest.TestCase):
    # 1999 has 52 Mondays, so the abstract year ends with sequence 52.
    LAST, FIRST = ("998000052", "1999-12-27"), ("999000001", "2000-01-03")

    def run_pair(self, cal: quality.DrawCalendar | None, last=None) -> dict[str, object]:
        log = observed(dated(*(last or self.LAST)), dated(*self.FIRST))
        return report(log, calendar=cal, today=date(2000, 1, 4), first_period=(last or self.LAST)[0])

    def test_uncovered_calendar_is_unverified(self) -> None:
        result = self.run_pair(quality.DrawCalendar("abstract-empty"))
        self.assertEqual(result["unverified_boundaries"], [998])
        self.assertEqual([s["rows"] for s in result["segments"]], [1, 1])
        self.assertIn("GAP_UNVERIFIED", result["status"])

    def test_verified_boundary_joins_segments(self) -> None:
        result = self.run_pair(calendar())
        self.assertEqual((result["unverified_boundaries"], result["status"]), ([], ["OK"]))
        self.assertEqual([s["rows"] for s in result["segments"]], [2])

    def test_scheduled_draw_in_between_or_uncovered_splits(self) -> None:
        cases = (
            (calendar(), ("998000051", "1999-12-20")),
            (calendar(added=frozenset({date(1999, 12, 30)})), None),
            (calendar(end=date(1999, 12, 31)), None),
        )
        for cal, last in cases:
            with self.subTest(cal=cal, last=last):
                self.assertEqual(self.run_pair(cal, last)["unverified_boundaries"], [998])

    def test_cancelled_draw_is_not_expected(self) -> None:
        cal = calendar(cancelled=frozenset({date(1999, 12, 27)}))
        result = self.run_pair(cal, ("998000051", "1999-12-20"))
        self.assertEqual(result["unverified_boundaries"], [])

    def test_year_count_mismatch_is_unverified(self) -> None:
        for seq in ("998000051", "998000053"):  # one too few, one too many (D-033)
            with self.subTest(seq=seq):
                log = observed(dated(seq, "1999-12-27"), dated(*self.FIRST))
                result = report(log, calendar=calendar(), first_period=seq)
                self.assertEqual(result["unverified_boundaries"], [998])

    def test_inner_gap_splits_segments(self) -> None:
        log = observed(dated("999000001", "2000-01-03"), dated("999000003", "2000-01-17"))
        result = report(log)
        self.assertEqual(result["missing"], ["999000002"])
        self.assertEqual(len(result["segments"]), 2)


def zipped(**members: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as out:
        for name, content in members.items():
            out.writestr(name, content)
    return buffer.getvalue()


class ArchiveTest(unittest.TestCase):
    def test_reads_members(self) -> None:
        self.assertEqual(archive.read_members(zipped(a=b"abstract")), {"a": b"abstract"})

    def test_rejects_unsafe_or_broken(self) -> None:
        cases = (b"abstract", b"", zipped(), zipped(**{"../x": b"1"}),
                 zipped(**{"/x": b"1"}), zipped(**{"a\\..\\x": b"1"}))
        for raw in cases:
            with self.subTest(raw=raw[:20]), self.assertRaises(archive.ArchiveError):
                archive.read_members(raw)

    def test_size_limit(self) -> None:
        with mock.patch.object(archive, "MAX_MEMBER_BYTES", 10), \
                self.assertRaises(archive.ArchiveError):
            archive.read_members(zipped(a=b"0" * 11))


class DownloadTest(unittest.TestCase):
    BASE = f"https://{fetch.CDN_HOST}/app/FilesForDownload/Download/LottoResult/"

    class Fake:
        def __init__(self, robots: object) -> None:
            self.robots, self.calls, self.min_interval = robots, [], 0.0

        def get(self, url: str) -> bytes:
            self.calls.append(url)
            if not url.endswith("robots.txt"):
                return zipped(a=url.encode())
            if isinstance(self.robots, Exception):
                raise self.robots
            return self.robots  # type: ignore[return-value]

    def run_years(self, robots: object, tmp: str, refresh=frozenset()):
        fake = self.Fake(robots)
        links = {"999": self.BASE + "2999.zip"}  # abstract year
        return fake, download.download_years(fake, links, Path(tmp), refresh)

    def test_missing_robots_allows_and_second_run_keeps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, first = self.run_years(fetch.FetchError("x", 404), tmp)
            fake, second = self.run_years(b"", tmp)
            self.assertEqual((first[0]["state"], second[0]["state"]), ("downloaded", "kept"))
            self.assertEqual(len(fake.calls), 1)  # robots only
            _, third = self.run_years(b"", tmp, frozenset({"999"}))
            self.assertEqual(third[0]["state"], "downloaded")

    def test_a_year_handed_over_by_the_owner_is_not_fetched_again(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            url = self.BASE + "2999.zip"
            path = download.register_owner_supplied(
                Path(tmp), zipped(a=b"abstract"), url,
                "https://github.com/Wen-2027/LOTTO_STUDIO/issues/999#issuecomment-1")
            fake, items = self.run_years(b"", tmp)
            self.assertEqual((items[0]["state"], items[0]["sha256"]), ("kept", path.stem))
            self.assertNotIn(url, fake.calls)
            # The year still in progress is refreshed, and the direct copy then counts.
            _, items = self.run_years(b"", tmp, frozenset({"999"}))
            self.assertEqual(items[0]["state"], "downloaded")
            _, again = self.run_years(b"", tmp)
            self.assertEqual(again[0]["sha256"], items[0]["sha256"])

    def test_refusal_or_server_error_downloads_nothing(self) -> None:
        for robots in (b"User-agent: *\nDisallow: /\n", fetch.FetchError("x", 503),
                       fetch.AccessDenied("HTTP 403")):
            with self.subTest(robots=robots), tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(fetch.FetchError):
                    self.run_years(robots, tmp)
                self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_cdn_path_scope(self) -> None:
        fetch.check_url(self.BASE + "2999.zip")
        for url in (f"https://{fetch.CDN_HOST}/", self.BASE + "a.zip",
                    self.BASE + "../2999.zip", self.BASE + "2999.zip?x=1",
                    f"https://u@{fetch.CDN_HOST}/robots.txt"):
            with self.subTest(url=url), self.assertRaises(fetch.AccessDenied):
                fetch.check_url(url)


class NoRedistributionTest(unittest.TestCase):
    """Until redistribution is confirmed, no draw data may leave the local data/."""

    def test_no_source_allows_redistribution(self) -> None:
        self.assertEqual([k for k, s in quality.SOURCES.items() if s.redistribution_confirmed], [])

    def test_repository_refuses_data_files(self) -> None:
        self.assertIn("/data/", (ROOT / ".gitignore").read_text("utf-8").splitlines())
        for rel in ("data/raw/x.bin", "data/canonical/draws_L.csv", "data/x.py", "x.zip"):
            with self.subTest(rel=rel):
                self.assertFalse(check_repo.is_allowed(rel))

    def test_app_does_not_read_the_data_layer(self) -> None:
        """Only the loaders of the user's own private data may import data/ (D-041, D-081).

        local_data is for the local machine only: it needs an environment variable and a
        loopback server.address (see test_ui_local_data). remote takes what the visitor's
        own browser brings, for that session only (see test_ui_remote_data).
        """
        pattern = re.compile(r"lotto_studio\.data\b|from \.+data\b|from \.+ import [^\n]*\bdata\b")
        files = [ROOT / "streamlit_app.py", *(ROOT / "src" / "lotto_studio").rglob("*.py")]
        users = [f.relative_to(ROOT).as_posix() for f in files
                 if f.parent.name != "data" and pattern.search(f.read_text("utf-8"))]
        self.assertEqual(sorted(users), ["src/lotto_studio/ui/local_data.py",
                                         "src/lotto_studio/ui/remote.py"])


class RobotsTest(unittest.TestCase):
    URL = DownloadTest.BASE + "2999.zip"

    def allowed(self, text: str, url: str = URL) -> bool:
        return robots.Robots(text.encode(), fetch.USER_AGENT).can_fetch(url)

    def test_cases_the_standard_library_lets_through(self) -> None:
        for rules in ("Disallow: /app/*.zip$", "Disallow: /*/FilesForDownload/",
                      "Allow: /\nDisallow: /app/"):
            with self.subTest(rules=rules):
                self.assertFalse(self.allowed(f"User-agent: *\n{rules}\n"))

    def test_longest_match_tie_and_anchor(self) -> None:
        self.assertTrue(self.allowed("User-agent: *\nDisallow: /app/\nAllow: /app/*.zip$"))
        self.assertTrue(self.allowed("User-agent: *\nDisallow: /app/\nAllow: /app/"))
        self.assertTrue(self.allowed("User-agent: *\nDisallow: /app/*.zi$"))
        self.assertFalse(self.allowed("User-agent: *\nDisallow: /%61pp/"))  # %61 = a
        self.assertTrue(self.allowed("User-agent: *\nDisallow:\n"))
        self.assertTrue(self.allowed(""))

    def test_groups(self) -> None:
        own = "User-agent: other\nUser-agent: Lotto-Studio-Data\nDisallow: /app/\n"
        self.assertFalse(self.allowed(own + "User-agent: *\nAllow: /\n"))
        self.assertTrue(self.allowed("User-agent: other\nDisallow: /\n"))
        split = "User-agent: *\nAllow: /x\nSitemap: s\nUser-agent: *\nDisallow: /app/\n"
        self.assertFalse(self.allowed(split))

    def test_unreadable_is_refused(self) -> None:
        for text in ("<html>error</html>", "Disallow: /\n", "User-agent: *\nDisalow: /\n",
                     "User-agent: *\nDisallow: app\n", "User-agent: *\nDisallow: /a$b\n"):
            with self.subTest(text=text), self.assertRaises(robots.RobotsError):
                self.allowed(text)
        with self.assertRaises(robots.RobotsError):
            robots.Robots("規則".encode("big5"), fetch.USER_AGENT)

    def test_crawl_delay(self) -> None:
        def delay(text: str) -> float:
            return robots.Robots(text.encode(), fetch.USER_AGENT).crawl_delay

        self.assertEqual(delay("User-agent: *\nCrawl-delay: 12\n"), 12.0)
        self.assertEqual(delay("User-agent: other\nCrawl-delay: 30\nDisallow: /x\n"), 0.0)
        for bad in ("x", "-1", "nan", "inf"):
            with self.subTest(bad=bad), self.assertRaises(robots.RobotsError):
                delay(f"User-agent: *\nCrawl-delay: {bad}\n")
        for seconds, expected in ((1, 5.0), (12, 12.0)):
            fake = DownloadTest.Fake(f"User-agent: *\nCrawl-delay: {seconds}\n".encode())
            with self.subTest(seconds=seconds), tempfile.TemporaryDirectory() as tmp:
                download.download_years(fake, {"999": self.URL}, Path(tmp), frozenset())
                self.assertEqual(fake.min_interval, expected)
        fake = DownloadTest.Fake(b"User-agent: *\nCrawl-delay: 3600\n")
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(fetch.AccessDenied):
            download.download_years(fake, {"999": self.URL}, Path(tmp), frozenset())
        self.assertEqual(len(fake.calls), 1)

    def test_many_wildcards_finish(self) -> None:
        self.assertTrue(self.allowed("User-agent: *\nDisallow: /" + "*a" * 200 + "b$\n"))


class HostAndArchiveBindingTest(unittest.TestCase):
    def test_every_host_is_checked_before_any_file(self) -> None:
        fake = DownloadTest.Fake(b"")
        links = {"998": DownloadTest.BASE + "2998.zip",
                 "999": "https://data.gov.tw/abstract.zip"}
        with tempfile.TemporaryDirectory() as tmp:
            download.download_years(fake, links, Path(tmp), frozenset())
        self.assertEqual([u.endswith("robots.txt") for u in fake.calls],
                         [True, True, False, False])

    def test_damaged_lzma_and_bzip2(self) -> None:
        for method in (zipfile.ZIP_LZMA, zipfile.ZIP_BZIP2):
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", method) as out:
                out.writestr("a", b"abstract" * 100)
            raw = bytearray(buffer.getvalue())
            raw[31 + 9:31 + 30] = b"\xff" * 21  # inside the compressed stream
            with self.subTest(method=method), self.assertRaises(archive.ArchiveError):
                archive.read_members(bytes(raw))

    def cli(self, tmp: str, *extra: str) -> int:
        mapping = Path(tmp) / "m.json"
        mapping.write_text(json.dumps(MAPPING), "utf-8")
        with contextlib.redirect_stderr(io.StringIO()), \
                contextlib.redirect_stdout(io.StringIO()):
            return data_cli.main(["--data-dir", str(Path(tmp) / "d"), "import", "--game", "L",
                                  "--mapping", str(mapping), "--date-format", "%Y-%m-%d",
                                  *extra])

    def test_official_id_needs_a_download_record(self) -> None:
        content = table(row(1)).to_csv(index=False).encode()
        with tempfile.TemporaryDirectory() as tmp:
            loose = Path(tmp) / "a.csv"
            loose.write_bytes(content)
            self.assertEqual(self.cli(tmp, "--file", str(loose), "--source-id",
                                      download.SOURCE_ID), 1)
            data = Path(tmp) / "d"
            unbound = store.save_raw(data, zipped(a=content), download.SOURCE_ID, "upload")
            self.assertEqual(self.cli(tmp, "--archive", unbound.stem, "--member", "a"), 1)
            bound = store.save_raw(data, zipped(a=content, b=b"x"), download.SOURCE_ID,
                                   DownloadTest.BASE + "2999.zip")
            self.assertEqual(self.cli(tmp, "--archive", bound.stem, "--member", "a"), 0)
            bound.write_bytes(zipped(a=content))  # altered after download
            self.assertEqual(self.cli(tmp, "--archive", bound.stem, "--member", "a"), 1)

    def test_years_refused_without_confirmation(self) -> None:
        closed = {download.SOURCE_ID: quality.Source(official=True, analysis_confirmed=True)}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(quality.SOURCES, closed), \
                mock.patch.object(data_cli, "Fetcher") as fetcher, \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(data_cli.main(["--data-dir", tmp, "years"]), 2)
        fetcher.assert_not_called()


class OwnerSuppliedTest(unittest.TestCase):
    URL = DownloadTest.BASE + "2999.zip"  # abstract year
    DECISION = "https://github.com/Wen-2027/LOTTO_STUDIO/issues/999#issuecomment-1"  # abstract

    def run_cli(self, data: Path, *argv: str) -> int:
        with mock.patch.object(data_cli, "Fetcher") as fetcher, \
                contextlib.redirect_stderr(io.StringIO()), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                code = data_cli.main(["--data-dir", str(data), *argv])
            except SystemExit as exc:  # argparse usage error
                code = int(exc.code)
        fetcher.assert_not_called()  # registering and importing never go online
        return code

    def test_register_then_import(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data, source = Path(tmp) / "d", Path(tmp) / "a.zip"
            source.write_bytes(zipped(a=table(row(1)).to_csv(index=False).encode()))
            mapping = Path(tmp) / "m.json"
            mapping.write_text(json.dumps(MAPPING), "utf-8")
            self.assertEqual(self.run_cli(data, "register", "--zip", str(source), "--url",
                                          self.URL, "--owner-supplied", "--decision",
                                          self.DECISION), 0)
            entry = json.loads((data / "manifest.jsonl").read_text("utf-8"))
            self.assertEqual(
                (entry["source_id"], entry["acquired_by"], entry["claimed_url"],
                 entry["platform_download"]),
                (download.OWNER_SOURCE_ID, "Owner", self.URL, False))
            self.assertNotIn(self.URL, download.known_origins(data))  # not "downloaded"
            self.assertEqual(self.run_cli(
                data, "import", "--game", "L", "--archive", entry["sha256"], "--member", "a",
                "--mapping", str(mapping), "--date-format", "%Y-%m-%d"), 0)
            log = (data / "observations" / "draws_L.csv").read_text("utf-8")
            self.assertIn(download.OWNER_SOURCE_ID, log)
            self.assertEqual(entry["decision"], self.DECISION)

    def test_record_without_decision_is_not_bound(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            for extra in ({}, {"decision": "https://example.invalid/x"}):
                path = store.save_raw(data, zipped(a=str(extra).encode()),
                                      download.OWNER_SOURCE_ID, f"owner_supplied:{self.URL}",
                                      **extra)
                with self.subTest(extra=extra), self.assertRaises(ValueError):
                    download.read_recorded(data, path.stem)

    def test_health_lists_owner_supplied_rows(self) -> None:
        owner = dated("999000001", "2000-01-03", source=download.OWNER_SOURCE_ID)
        result = quality.assess(owner)[1]
        self.assertEqual((result["owner_supplied_rows"], result["notes"]),
                         (1, [quality.CLAIMED_ORIGIN_NOTE, quality.RIGHTS_NOTE]))
        both = observed(owner, dated("999000001", "2000-01-03", source=download.SOURCE_ID))
        result = quality.assess(both)[1]
        self.assertEqual((result["owner_supplied_rows"], result["notes"]),
                         (0, [quality.RIGHTS_NOTE]))
        self.assertFalse(result["rights_fully_verified"])

    def test_flag_url_and_content_are_required(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data, good, bad = Path(tmp) / "d", Path(tmp) / "a.zip", Path(tmp) / "b.zip"
            good.write_bytes(zipped(a=b"abstract"))
            bad.write_bytes(b"abstract")
            self.assertEqual(self.run_cli(data, "register", "--zip", str(good),
                                          "--url", self.URL), 2)
            for decision in (None, "", "https://github.com/other/repo/issues/1#issuecomment-1",
                             "https://github.com/Wen-2027/LOTTO_STUDIO/issues/1",
                             self.DECISION + "\n"):
                extra = [] if decision is None else ["--decision", decision]
                with self.subTest(decision=decision):
                    self.assertNotEqual(self.run_cli(
                        data, "register", "--zip", str(good), "--url", self.URL,
                        "--owner-supplied", *extra), 0)
            for zip_path, url in ((good, "https://example.invalid/2999.zip"),
                                  (good, f"https://{fetch.CDN_HOST}/robots.txt"),
                                  (good, "https://data.gov.tw/2999.zip"), (bad, self.URL)):
                with self.subTest(url=url, zip=zip_path.name):
                    self.assertNotEqual(self.run_cli(
                        data, "register", "--zip", str(zip_path), "--url", url,
                        "--owner-supplied", "--decision", self.DECISION), 0)
            self.assertFalse((data / "manifest.jsonl").exists())

    def test_same_origin_is_not_a_second_source(self) -> None:
        both = observed(dated("999000001", "2000-01-03", source=download.SOURCE_ID),
                        dated("999000001", "2000-01-03", source=download.OWNER_SOURCE_ID))
        result = quality.assess(both)[1]
        self.assertEqual((result["verified_rows"], result["single_source_rows"]), (1, 1))
        for key in (download.SOURCE_ID, download.OWNER_SOURCE_ID):
            self.assertFalse(quality.SOURCES[key].redistribution_confirmed)


class RightsMarkerTest(unittest.TestCase):
    def test_manifest_marks_unverified_sources(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for number, key in enumerate((download.SOURCE_ID, download.OWNER_SOURCE_ID,
                                          "abstract-test")):
                store.save_raw(Path(tmp), str(number).encode(), key, "memory")
            lines = (Path(tmp) / "manifest.jsonl").read_text("utf-8").splitlines()
        entries = [json.loads(line) for line in lines]
        for entry in entries[:2]:
            self.assertEqual((entry["rights_fully_verified"], entry["rights_note"]),
                             (False, quality.RIGHTS_NOTE))
        self.assertNotIn("rights_note", entries[2])

    def test_marker_survives_when_everything_is_quarantined(self) -> None:
        log = observed(*(dated("999000001", "2000-01-03", extra=value,
                               source=download.SOURCE_ID) for value in ("7", "8")))
        result = quality.assess(log)[1]
        self.assertEqual((result["rows"], result["rights_fully_verified"], result["notes"]),
                         (0, False, [quality.RIGHTS_NOTE]))


class OfficialCalendarTest(unittest.TestCase):
    """Announced schedule facts only; no draw results."""

    def test_announced_period_numbers_are_reproduced(self) -> None:
        cal = schedule.CALENDARS["L"]
        for year in schedule.LOTTO_ADDED:
            for day, sequence in schedule.announced(year):
                days = cal._days(date(day.year, 1, 1), day)
                with self.subTest(day=day):
                    self.assertEqual((len(days), days[-1]), (sequence, day))

    def test_coverage(self) -> None:
        lotto, super_lotto = schedule.CALENDARS["L"], schedule.CALENDARS["P"]
        self.assertEqual(sum(len(schedule.announced(y)) for y in schedule.LOTTO_ADDED), 127)
        for year in range(2007, 2028):
            self.assertIsNotNone(lotto.year_end(year), year)
        self.assertIsNone(lotto.year_end(2006))
        self.assertIsNone(lotto.year_end(2028))
        for year in range(2008, 2024):
            self.assertIsNotNone(super_lotto.year_end(year), year)
        for year in (2007, 2024, 2025, 2026, 2027):
            self.assertIsNone(super_lotto.year_end(year), year)
        self.assertFalse(super_lotto.is_draw_day(date(2008, 1, 3)))
        self.assertTrue(super_lotto.is_draw_day(date(2008, 1, 24)))

    def test_2027_lunar_new_year(self) -> None:
        cal = schedule.CALENDARS["L"]
        added = [day for day, _ in schedule.announced(116)]
        self.assertEqual((len(added), min(added), max(added)),
                         (14, date(2027, 2, 1), date(2027, 2, 20)))
        self.assertEqual(cal.year_end(2026), (118, date(2026, 12, 29)))
        self.assertTrue(cal.adjacent(date(2026, 12, 29), date(2027, 1, 1)))
        self.assertTrue(cal.adjacent(date(2027, 1, 29), date(2027, 2, 1)))
        self.assertFalse(cal.adjacent(date(2027, 2, 2), date(2027, 2, 5)))  # added in between


class UpdateTest(unittest.TestCase):
    """Abstract years 998/999; nothing here is a draw record."""

    class Site:
        def __init__(self, files: dict[str, bytes], error: Exception | None = None) -> None:
            self.files, self.error, self.min_interval, self.calls = files, error, 0.0, []

        def get(self, url: str) -> bytes:
            self.calls.append(url)
            if url == fetch.PLATFORM_INDEX_URL:
                rows = [dict.fromkeys(index.COLUMNS, "x") | {
                    "資料所屬年度": year, "下載連結": f"{DownloadTest.BASE}2{year}.zip"}
                    for year in ("998", "999")]
                return json.dumps(rows).encode()
            if self.error:
                raise self.error
            return b"" if url.endswith("robots.txt") else self.files[url[-7:-4]]

        def zips(self) -> list[str]:
            return [u[-8:] for u in self.calls if u.endswith(".zip")]

    PLAN = json.dumps({"date_format": "%Y-%m-%d", "games": {
        "L": {"member": "l*.csv", "mapping": MAPPING}}}).encode()

    def files(self, *older: int) -> dict[str, bytes]:
        def archive_of(year: str, numbers: tuple[int, ...]) -> bytes:
            rows = [(f"{year}{n:06d}", f"2000-{int(year) - 997:02d}-{n:02d}", *row(1)[2:])
                    for n in numbers]
            return zipped(**{"l.csv": table(*rows).to_csv(index=False).encode()})

        return {"998": archive_of("998", older or (1, 2)), "999": archive_of("999", (1,))}

    def run_update(self, data: Path, site: "UpdateTest.Site", plan: bytes | None = PLAN):
        loaded = update.load_plan(plan) if plan else None
        return update.run_update(site, data, None, loaded)  # type: ignore[arg-type]

    def test_incremental_and_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data, files = Path(tmp), self.files()
            pending = self.run_update(data, self.Site(files), plan=None)
            self.assertIn("pending", pending["import"])
            self.assertFalse((data / "observations").exists())
            site = self.Site(files)
            first = self.run_update(data, site)  # already stored years are imported now
            self.assertEqual(site.zips(), ["2999.zip"])  # only the latest is fetched again
            self.assertEqual(first["import"]["imported"], ["999:L", "998:L"])
            self.assertEqual(first["health"]["L"]["rows"], 3)
            again = self.run_update(data, self.Site(files))
            self.assertEqual(again["import"]["imported"], [])
            self.assertEqual(again["health"]["L"]["rows"], 3)

    def test_gap_year_is_fetched_again(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            self.run_update(data, self.Site(self.files(1, 3)))
            self.assertEqual(update.years_with_gaps(data, 999), {998})
            site = self.Site(self.files(1, 2, 3))
            result = self.run_update(data, site)
            self.assertEqual(site.zips(), ["2999.zip", "2998.zip"])
            self.assertEqual(result["health"]["L"]["missing"], [])
            self.assertEqual(update.years_with_gaps(data, 999), set())

    def test_failed_import_is_retried(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data, files = Path(tmp), self.files()
            with mock.patch.object(update, "import_csv", side_effect=draws.DataError("x")):
                failed = self.run_update(data, self.Site(files))["import"]
            self.assertEqual([f["year"] for f in failed["failures"]], ["999", "998"])
            result = self.run_update(data, self.Site(files))
            self.assertEqual(result["import"]["imported"], ["999:L", "998:L"])

    def test_bad_plan_or_no_match(self) -> None:
        two = {"998": zipped(**{"l1.csv": b"a", "l2.csv": b"a"})}
        other = {"998": zipped(x=b"a")}
        for files, reason in ((two, "several members"), (other, "no member matches")):
            files["999"] = files["998"]
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as tmp:
                result = self.run_update(Path(tmp), self.Site(files))["import"]
                self.assertEqual(result["imported"], [])
                self.assertEqual(len(result["failures"]), 2)
                self.assertIn(reason, result["failures"][0]["reason"])
        for bad in (b"", b"[]", b"{}", b'{"date_format": "x", "games": {}}',
                    b'{"date_format": "x", "games": {"Z": {"member": "a", "mapping": {}}}}'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                update.load_plan(bad)

    def test_deleted_observations_are_imported_again(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data, files = Path(tmp), self.files()
            self.run_update(data, self.Site(files))
            manifest = (data / "manifest.jsonl").read_text("utf-8").count("!l.csv")
            (data / "observations" / "draws_L.csv").unlink()
            result = self.run_update(data, self.Site(files))
            self.assertEqual(result["import"]["imported"], ["999:L", "998:L"])
            self.assertEqual(result["health"]["L"]["rows"], 3)
            self.assertEqual((data / "manifest.jsonl").read_text("utf-8").count("!l.csv"),
                             manifest)  # re-importing does not grow the manifest

    def test_wrong_plan_types_are_logged_before_going_online(self) -> None:
        good = json.loads(self.PLAN)
        for change in ({"first_period": 998000001}, {"first_period": ["998000001"]},
                       {"mapping": MAPPING | {"m1": ["m1"]}}, {"member": 1}):
            plan = json.loads(self.PLAN)
            plan["games"]["L"] = good["games"]["L"] | change
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.object(data_cli, "Fetcher") as factory, \
                    contextlib.redirect_stderr(io.StringIO()):
                path = Path(tmp) / "plan.json"
                path.write_text(json.dumps(plan), "utf-8")
                self.assertEqual(data_cli.main(
                    ["--data-dir", tmp, "update", "--import-plan", str(path)]), 1)
                factory.assert_not_called()
                entry = json.loads((Path(tmp) / "update_log.jsonl").read_text("utf-8"))
                self.assertEqual(entry["status"], "failed")

    def test_cli_logs_and_stops(self) -> None:
        for error, code, status in ((fetch.FetchError("HTTP 503", 503), 1, "failed"),
                                    (fetch.AccessDenied("HTTP 403"), 2, "denied")):
            site = self.Site({}, error)
            with self.subTest(status=status), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.object(data_cli, "Fetcher", return_value=site) as factory, \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(data_cli.main(["--data-dir", tmp, "update"]), code)
                self.assertEqual(factory.call_args.kwargs["attempts"], 1)
                self.assertEqual(len(site.calls), 2)  # index, then robots; no file
                entry = json.loads((Path(tmp) / "update_log.jsonl").read_text("utf-8"))
                self.assertEqual(entry["status"], status)


class StoreTest(unittest.TestCase):
    def test_raw_snapshot_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = store.save_raw(Path(tmp), b"abstract", "abstract-test", "memory")
            self.assertEqual(path.read_bytes(), b"abstract")
            self.assertEqual(len((Path(tmp) / "manifest.jsonl").read_text().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()

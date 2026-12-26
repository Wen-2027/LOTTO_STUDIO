"""Data pipeline tests.

No draw record is built (D-086): tables are empty, files are opaque bytes, and the step that
reads rows out of a member is stood in for. Sources "abstract-test", years 998/999.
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
from datetime import date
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


def table() -> pd.DataFrame:
    """A table with the columns and no row."""
    return pd.DataFrame(columns=list(COLS), dtype="string")


HEADER_ONLY = (",".join(draws.CANONICAL) + "\n").encode()


class DrawTest(unittest.TestCase):
    def test_canonical_header_only_and_row_hashes(self) -> None:
        self.assertTrue(draws.load_canonical(HEADER_ONLY).empty)
        cells = ("" if c in (*draws.MAIN, "extra") else "x" for c in draws.CANONICAL)
        junk = (",".join(cells) + "\n").encode()
        with self.assertRaisesRegex(draws.DataError, "row hashes"):
            draws.load_canonical(HEADER_ONLY + junk)

    def test_no_default_mapping(self) -> None:
        with self.assertRaises(draws.DataError):
            draws.normalise(table(), "L", {}, "%Y-%m-%d", "abstract-test", "t")

    def test_empty_data_is_refused(self) -> None:
        with self.assertRaisesRegex(draws.DataError, "no rows"):
            draws.normalise(table(), "L", MAPPING, "%Y-%m-%d", "abstract-test", "t")
        with self.assertRaisesRegex(draws.DataError, "no observations"):
            quality.assess(draws.load_canonical(HEADER_ONLY))

    def test_gaps_are_unknown_without_periods(self) -> None:
        empty = pd.Series([], dtype="string")
        self.assertIsNone(draws.missing_periods(empty))
        self.assertIsNone(draws.missing_periods(pd.Series(["abc"])))
        for value in ("", "999", "abc", "1111111111"):
            with self.subTest(value=value), self.assertRaises(draws.DataError):
                draws.missing_periods(empty, value)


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


def calendar(end: date = date(2000, 12, 31), **kwargs: object) -> quality.DrawCalendar:
    """Abstract calendar: draws on Mondays (not a real schedule)."""
    rule = quality.ScheduleRule(date(1999, 1, 1), end, frozenset({0}),
                                "abstract-test", date(2000, 1, 1))
    return quality.DrawCalendar("abstract", (rule,), **kwargs)  # type: ignore[arg-type]


class RegistryTest(unittest.TestCase):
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


class AdjacencyTest(unittest.TestCase):
    """Year boundaries on an abstract calendar: dates of the calendar only, no results."""

    LAST, FIRST = date(1999, 12, 27), date(2000, 1, 3)

    def test_uncovered_is_unverified(self) -> None:
        empty = quality.DrawCalendar("abstract-empty")
        self.assertIsNone(empty.adjacent(self.LAST, self.FIRST))
        self.assertIsNone(calendar(end=date(1999, 12, 31)).adjacent(self.LAST, self.FIRST))

    def test_a_scheduled_draw_in_between_splits(self) -> None:
        self.assertTrue(calendar().adjacent(self.LAST, self.FIRST))
        self.assertFalse(calendar().adjacent(date(1999, 12, 20), self.FIRST))
        added = calendar(added=frozenset({date(1999, 12, 30)}))
        self.assertFalse(added.adjacent(self.LAST, self.FIRST))

    def test_cancelled_draw_is_not_expected(self) -> None:
        cal = calendar(cancelled=frozenset({self.LAST}))
        self.assertTrue(cal.adjacent(date(1999, 12, 20), self.FIRST))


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
        content = b"abstract"
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(update, "import_csv", return_value=({}, 1)) as imported:
            loose = Path(tmp) / "a.csv"
            loose.write_bytes(content)
            self.assertEqual(self.cli(tmp, "--file", str(loose), "--source-id",
                                      download.SOURCE_ID), 1)
            data = Path(tmp) / "d"
            unbound = store.save_raw(data, zipped(a=content), download.SOURCE_ID, "upload")
            self.assertEqual(self.cli(tmp, "--archive", unbound.stem, "--member", "a"), 1)
            imported.assert_not_called()
            bound = store.save_raw(data, zipped(a=content, b=b"x"), download.SOURCE_ID,
                                   DownloadTest.BASE + "2999.zip")
            self.assertEqual(self.cli(tmp, "--archive", bound.stem, "--member", "a"), 0)
            self.assertEqual(imported.call_args.args[2:4], (content, download.SOURCE_ID))
            bound.write_bytes(zipped(a=content))  # altered after download
            self.assertEqual(self.cli(tmp, "--archive", bound.stem, "--member", "a"), 1)
            self.assertEqual(imported.call_count, 1)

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

    def test_register_then_hand_to_the_import(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data, source = Path(tmp) / "d", Path(tmp) / "a.zip"
            source.write_bytes(zipped(a=b"abstract"))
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
            with mock.patch.object(update, "import_csv", return_value=({}, 1)) as imported:
                self.assertEqual(self.run_cli(
                    data, "import", "--game", "L", "--archive", entry["sha256"], "--member", "a",
                    "--mapping", str(mapping), "--date-format", "%Y-%m-%d"), 0)
            self.assertEqual(imported.call_args.args[2:4],
                             (b"abstract", download.OWNER_SOURCE_ID))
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
    """Abstract years 998/999; members are opaque and the row import is stood in for."""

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

    def files(self) -> dict[str, bytes]:
        return {year: zipped(**{"l.csv": f"abstract {year}".encode()}) for year in ("998", "999")}

    def run_update(self, data: Path, site: "UpdateTest.Site", plan: bytes | None = PLAN):
        loaded = update.load_plan(plan) if plan else None
        return update.run_update(site, data, None, loaded)  # type: ignore[arg-type]

    def test_every_stored_file_is_imported_on_every_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data, files = Path(tmp), self.files()
            pending = self.run_update(data, self.Site(files), plan=None)
            self.assertIn("pending", pending["import"])
            self.assertFalse((data / "observations").exists())
            site = self.Site(files)
            with mock.patch.object(update, "import_csv", return_value=({}, 1)) as imported:
                first = self.run_update(data, site)  # already stored years are imported now
            self.assertEqual(site.zips(), ["2999.zip"])  # only the latest is fetched again
            self.assertEqual(first["import"]["imported"], ["999:L", "998:L"])
            with mock.patch.object(update, "import_csv", return_value=({}, 0)) as repeated:
                again = self.run_update(data, self.Site(files))
            self.assertEqual(again["import"]["imported"], [])  # nothing added this time
            self.assertEqual((imported.call_count, repeated.call_count), (2, 2))

    def test_gap_year_is_fetched_again(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            self.run_update(data, self.Site(self.files()), plan=None)
            site = self.Site(self.files())
            with mock.patch.object(update, "years_with_gaps", return_value={998}):
                self.run_update(data, site, plan=None)
            self.assertEqual(site.zips(), ["2999.zip", "2998.zip"])

    def test_failed_import_is_retried(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data, files = Path(tmp), self.files()
            with mock.patch.object(update, "import_csv", side_effect=draws.DataError("x")):
                failed = self.run_update(data, self.Site(files))["import"]
            self.assertEqual([f["year"] for f in failed["failures"]], ["999", "998"])
            with mock.patch.object(update, "import_csv", return_value=({}, 1)):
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

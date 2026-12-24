"""Data pipeline tests.

Every input here is an ABSTRACT TEST VALUE (periods 999..., sources
"abstract-test"). None of it is a draw record; none is written to data/.
"""
from __future__ import annotations

import contextlib
import http.client
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import pandas as pd  # noqa: E402

import data_cli  # noqa: E402

from lotto_studio.data import draws, fetch, index, store  # noqa: E402

COLS = ("period", "draw_date", *draws.MAIN, "extra")
MAPPING = {c: c for c in COLS}


def table(*rows: tuple[str, ...]) -> pd.DataFrame:
    return pd.DataFrame(list(rows), columns=list(COLS), dtype="string")


def row(seq: int, numbers=("6", "5", "4", "3", "2", "1"), extra="7") -> tuple[str, ...]:
    return (f"999{seq:06d}", "2000-01-01", *numbers, extra)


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
        self.assertEqual(draws.health(frame)["missing_extra"], 1)

    def test_no_default_mapping(self) -> None:
        with self.assertRaises(draws.DataError):
            draws.normalise(table(row(1)), "L", {}, "%Y-%m-%d", "abstract-test", "t")

    def test_merge_idempotent_and_conflict(self) -> None:
        first = canonical(row(1), row(3))
        self.assertEqual(len(draws.merge(first, first)), 2)
        with self.assertRaises(draws.DataError):
            draws.merge(first, canonical(row(1, extra="8")))

    def test_roc_date_and_health_status(self) -> None:
        frame = draws.normalise(table(("abc", "089/01/01", *row(1)[2:])), "L", MAPPING,
                                "ROC", "abstract-test", "t")
        self.assertEqual(frame.loc[0, "draw_date"], "2000-01-01")
        self.assertEqual(draws.health(frame)["status"], ["STALE", "GAP_UNVERIFIED"])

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
            self.assertEqual(list(Path(tmp).iterdir()), [])


class GapTest(unittest.TestCase):
    def test_leading_gap(self) -> None:
        frame = canonical(row(3), row(4))
        unknown = draws.health(frame)
        self.assertEqual(unknown["missing"], [])
        self.assertIn("GAP_UNVERIFIED", unknown["status"])
        known = draws.health(frame, first_period="999000001")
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


class YearEndTest(unittest.TestCase):
    def test_earlier_year_end_is_never_reported_ok(self) -> None:
        later = ("998000001", "1999-01-01", *row(1)[2:])
        frame = canonical(later, row(1))
        report = draws.health(frame, today=date(2000, 1, 2), first_period="998000001")
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["unverified_year_ends"], [998])
        self.assertEqual(report["status"], ["GAP_UNVERIFIED"])

    def test_single_year_with_launch_period_can_be_ok(self) -> None:
        report = draws.health(canonical(row(1)), today=date(2000, 1, 2),
                              first_period="999000001")
        self.assertEqual((report["unverified_year_ends"], report["status"]), ([], ["OK"]))


class StoreTest(unittest.TestCase):
    def test_raw_snapshot_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = store.save_raw(Path(tmp), b"abstract", "abstract-test", "memory")
            self.assertEqual(path.read_bytes(), b"abstract")
            self.assertEqual(len((Path(tmp) / "manifest.jsonl").read_text().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()

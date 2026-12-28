"""T-152: a manifest.jsonl whose last write was cut off. No draw and no source record is made
up: every line is written by the product's own save_raw for a table with its header and no
row (the empty state, D-086), under an id that says so; the test only cuts the file.

Also a damaged raw copy of that same table (T-163), and a cut update_log.jsonl (T-167) whose
records are those of real refusals: an update started while the directory is locked."""
from __future__ import annotations

import contextlib
import hashlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts"):
    sys.path.insert(0, str(ROOT / extra))

import data_cli  # noqa: E402

from lotto_studio.data import download, draws, lock, provenance, runs, store, update  # noqa: E402

TABLE = (",".join(draws.CANONICAL) + "\n").encode()
DIGEST = hashlib.sha256(TABLE).hexdigest()
SOURCE = "local:empty-table"
FIRST, SECOND, THIRD = "empty-table:first", "empty-table:空表", "empty-table:third"


class CutManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manifest = self.root / "manifest.jsonl"
        for origin in (FIRST, SECOND):
            store.save_raw(self.root, TABLE, SOURCE, origin)
        self.whole = self.manifest.read_bytes()

    def recorded(self, origin: str) -> bool:
        return store.recorded(self.root, TABLE, SOURCE, origin)

    def cut_and_check(self, end: int) -> None:
        self.manifest.write_bytes(self.whole[:end])
        with self.assertLogs(store.__name__, "WARNING") as said:
            self.assertTrue(self.recorded(FIRST))
        self.assertEqual(len(said.output), 1)
        self.assertIn("第 2 行", said.output[0])
        with self.assertLogs(store.__name__, "WARNING"):
            self.assertFalse(self.recorded(SECOND))
            self.assertEqual(download.known_origins(self.root), {FIRST: DIGEST})
            # The refusal of an unrecorded file, not a failure to read the manifest.
            with self.assertRaisesRegex(ValueError, "no download or registration record"):
                download.read_recorded(self.root, DIGEST)
        self.assertEqual(provenance.read_facts(self.root), ((), True))

        store.save_raw(self.root, TABLE, SOURCE, THIRD)
        lines = self.manifest.read_bytes().split(b"\n")
        self.assertEqual(lines[1], self.whole[:end].split(b"\n")[1])  # left as it was
        self.assertEqual((len(lines), lines[-1]), (4, b""))
        with self.assertLogs(store.__name__, "WARNING"):
            self.assertEqual([e["origin"] for e in store.read_manifest(self.root)],
                             [FIRST, THIRD])

    def test_cut_inside_a_record(self) -> None:
        self.cut_and_check(len(self.whole) - 10)

    def test_cut_inside_a_character(self) -> None:
        end = self.whole.index("空".encode()) + 1
        with self.assertRaises(UnicodeDecodeError):
            self.whole[:end].decode("utf-8")
        self.cut_and_check(end)

    def test_a_whole_record_without_its_end_of_line_is_kept(self) -> None:
        self.manifest.write_bytes(self.whole.rstrip(b"\r\n"))
        store.save_raw(self.root, TABLE, SOURCE, THIRD)
        with self.assertNoLogs(store.__name__, "WARNING"):
            self.assertEqual([e["origin"] for e in store.read_manifest(self.root)],
                             [FIRST, SECOND, THIRD])

    def test_a_sound_manifest_gets_no_blank_line(self) -> None:
        self.assertEqual(len(self.whole.split(b"\n")), 3)
        with self.assertNoLogs(store.__name__, "WARNING"):
            self.assertTrue(self.recorded(SECOND))
        self.assertEqual(provenance.read_facts(self.root), ((), False))


class DamagedRawCopyTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.copy = store.save_raw(self.root, TABLE, SOURCE, FIRST)

    def test_a_cut_or_empty_copy_is_not_known_and_the_same_bytes_repair_it(self) -> None:
        for end in (len(TABLE) - 5, 0):
            with self.subTest(end=end):
                self.copy.write_bytes(TABLE[:end])
                self.assertFalse(store.recorded(self.root, TABLE, SOURCE, FIRST))
                self.assertEqual(download.known_origins(self.root), {})  # fetched again
                store.save_raw(self.root, TABLE, SOURCE, FIRST)
                self.assertEqual(self.copy.read_bytes(), TABLE)
                self.assertTrue(store.recorded(self.root, TABLE, SOURCE, FIRST))
                self.assertEqual(download.known_origins(self.root), {FIRST: DIGEST})

    def test_a_sound_copy_is_not_written_again(self) -> None:
        with mock.patch.object(store, "write_atomic", side_effect=AssertionError):
            store.save_raw(self.root, TABLE, SOURCE, SECOND)


class CutUpdateLogTests(unittest.TestCase):
    def test_the_next_record_starts_on_its_own_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data, log = Path(tmp), Path(tmp) / "update_log.jsonl"

            def refused_run() -> None:
                with lock.data_lock(data), mock.patch.object(
                        data_cli, "Fetcher", side_effect=AssertionError), \
                        contextlib.redirect_stderr(io.StringIO()):
                    data_cli.main(["--data-dir", tmp, "--lock-timeout", "0", "update"])

            refused_run()
            cut = log.read_bytes()[:-10]
            log.write_bytes(cut)
            self.assertEqual(update.last_run(data), {"at": "", "status": "unreadable"})
            refused_run()
            lines = log.read_bytes().split(b"\n")
            self.assertEqual((len(lines), lines[0], lines[-1]), (3, cut.rstrip(b"\r"), b""))
            self.assertEqual(update.last_run(data)["status"], "failed")
            self.assertEqual(runs.read_run(data).attempt, "failed")
            refused_run()  # a sound log gets no blank line
            self.assertEqual(len(log.read_bytes().split(b"\n")), 4)


if __name__ == "__main__":
    unittest.main()

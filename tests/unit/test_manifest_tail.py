"""T-152: a manifest.jsonl whose last write was cut off. No draw and no source record is made
up: every line is written by the product's own save_raw for a table with its header and no
row (the empty state, D-086), under an id that says so; the test only cuts the file.

Also a damaged raw copy of that same table (T-163), what a snapshot does with a damaged copy
(T-172, T-173; the other bytes there are another header of the product's own columns), and a cut
update_log.jsonl (T-167, T-174) whose records are those of real refusals: an update started while
the directory is locked."""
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
for extra in ("src", "scripts", "deploy/nas"):
    sys.path.insert(0, str(ROOT / extra))

import data_cli  # noqa: E402
import install  # noqa: E402

from lotto_studio.data import (daily, download, draws, lock, provenance, runs,  # noqa: E402
                               snapshot, store, update)

TABLE = (",".join(draws.CANONICAL) + "\n").encode()
DIGEST = hashlib.sha256(TABLE).hexdigest()
OTHER = (",".join((*snapshot.ROW_FIELDS, "content_sha256")) + "\n").encode()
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


def damage(path: Path) -> None:
    """Cut a file in place, so that every hard link to it is cut too."""
    path.chmod(0o644)  # a snapshot made it read-only
    path.write_bytes(path.read_bytes()[:-5])


class SnapshotOfDamagedCopyTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def save(self, content: bytes, origin: str, source: str = SOURCE) -> Path:
        return store.save_raw(self.root, content, source, origin)

    def create(self) -> dict[str, str]:
        return snapshot.create(self.root, "ref")

    def left_out(self, copy: Path) -> None:
        held = copy.read_bytes()
        with self.assertLogs(snapshot.__name__, "WARNING") as said:
            release = Path(self.create()["path"])
        self.assertEqual(len(said.output), 1)
        self.assertIn(copy.name, said.output[0])
        self.assertEqual(snapshot.verify(release), [])
        self.assertFalse((release / "raw" / copy.name).exists())
        self.assertEqual(copy.read_bytes(), held)  # neither removed nor changed

    def refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "raw files"):
            self.create()

    def test_other_bytes_of_the_same_origin_end_the_refusal(self) -> None:
        self.assertNotEqual(OTHER, TABLE)
        copy = self.save(TABLE, FIRST)
        damage(copy)
        self.refused()
        self.save(OTHER, SECOND)  # another origin says nothing about this copy
        self.refused()
        self.save(OTHER, FIRST)
        self.left_out(copy)

    def test_every_origin_of_the_copy_must_be_stored_again(self) -> None:
        copy = self.save(TABLE, FIRST)
        self.save(TABLE, SECOND)
        damage(copy)
        self.save(OTHER, FIRST)
        self.refused()
        self.save(OTHER, SECOND)
        self.left_out(copy)

    def test_the_newer_copy_must_be_intact(self) -> None:
        copy = self.save(TABLE, FIRST)
        newer = self.save(OTHER, FIRST)
        damage(copy)
        damage(newer)
        self.refused()

    def test_a_newer_copy_that_is_gone_replaces_nothing(self) -> None:
        copy = self.save(TABLE, FIRST)
        newer = self.save(OTHER, FIRST)
        damage(copy)
        newer.unlink()  # no damaged file is left to refuse on its own account
        self.refused()

    def test_a_page_of_another_day_replaces_nothing(self) -> None:
        """The daily page is one address with another draw each day. The label of this file
        stands in for its id, so that no table is recorded as a page of that source."""
        self.assertIn(daily.SOURCE_ID, store.PER_DATE_SOURCES)
        copy = self.save(TABLE, FIRST)
        self.save(OTHER, FIRST)
        damage(copy)
        with mock.patch.object(store, "PER_DATE_SOURCES", frozenset({SOURCE})):
            self.refused()
        self.left_out(copy)  # the same records under a source that is not per date

    def test_a_download_replaces_a_registration_of_the_same_origin(self) -> None:
        copy = self.save(TABLE, f"owner_supplied:{FIRST}", f"{SOURCE}:owner_supplied")
        damage(copy)
        self.save(OTHER, FIRST)
        self.left_out(copy)

    def test_a_member_of_a_replaced_archive(self) -> None:
        """Stand-ins for the archive and its member: the two tables, then two repository files."""
        first = self.save(TABLE, FIRST)
        member = self.save(OTHER, f"{first.stem}!member")
        damage(member)
        second = self.save((ROOT / "requirements.txt").read_bytes(), FIRST)
        self.refused()  # the new archive's member is not stored yet
        self.save((ROOT / "AGENTS.md").read_bytes(), f"{second.stem}!member")
        self.left_out(member)

    def test_a_release_damaged_with_the_original_is_not_called_unchanged(self) -> None:
        copy = self.save(TABLE, FIRST)
        first = self.create()
        release = Path(first["path"])
        if not (release / "raw" / copy.name).samefile(copy):
            self.skipTest("no hard links here")
        damage(copy)
        self.assertNotEqual(snapshot.verify(release), [])
        self.save(TABLE, FIRST)  # repaired: a new file, the release keeps the cut one
        with self.assertLogs(snapshot.__name__, "WARNING") as said:
            second = self.create()
        self.assertIn(release.name, said.output[0])
        self.assertEqual(second["state"], "created")
        self.assertNotEqual(second["path"], first["path"])
        self.assertEqual(snapshot.verify(Path(second["path"]), second["sums_sha256"]), [])
        self.assertNotEqual(snapshot.verify(release), [])  # the old one is left as it is
        self.assertEqual(self.create(), {**second, "state": "unchanged"})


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
            told = install.recent_runs(log)  # T-174: what the NAS report takes from this log
            self.assertEqual(told[0], ["", "unreadable", None, None])
            self.assertEqual([row[1] for row in told[1:]], ["failed", "failed"])
            log.write_bytes(log.read_bytes()[:-10])  # the last line, as a write cut off
            self.assertEqual(install.recent_runs(log)[-1], ["", "unreadable", None, None])
            self.assertEqual(install.recent_runs(data / "none.jsonl"), [])


if __name__ == "__main__":
    unittest.main()

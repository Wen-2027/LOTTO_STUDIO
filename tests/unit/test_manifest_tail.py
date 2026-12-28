"""T-152: a manifest.jsonl whose last write was cut off. No draw and no source record is made
up: every line is written by the product's own save_raw for a table with its header and no
row (the empty state, D-086), under an id that says so; the test only cuts the file."""
from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.data import download, draws, provenance, store  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()

"""Source records of dataset 72921, read for the attribution (T-82).

The record files are made up (hashes, times, names) and exist only in temporary directories.
No draw record is built (D-086), so what the views show for imported draws is not tested.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import test_ui_local_data as fixtures
from lotto_studio.data import provenance
from lotto_studio.ui import local_data

DIRECT = "tlc:72921-linked-zip"
OWNER = "tlc:72921-linked-zip:owner_supplied"
CDN = "https://cdn.taiwanlottery.com.tw/abstract-test"
TIME = "2001-02-03T04:05:06Z"


def record(source_id: str, origin: str, digit: str = "a", time: str = TIME) -> dict[str, str]:
    return {"sha256": digit * 64, "source_id": source_id, "origin": origin, "retrieved_at": time}


def manifest(root: Path, *records: object) -> None:
    lines = [r if isinstance(r, str) else json.dumps(r) for r in records]
    (root / "manifest.jsonl").write_text("\n".join(lines) + "\n", "utf-8")


class ManifestTest(fixtures.Base):
    def test_recorded_files_and_link_list(self) -> None:
        manifest(self.root,
                 record(DIRECT, f"{CDN}/a.zip"),
                 record(OWNER, f"owner_supplied:{CDN}/b.zip", "b"),
                 record(DIRECT, f"{'a' * 64}!member.csv", "c"),  # unpacked, not a source file
                 record("data.gov.tw:72921:index", "https://data.gov.tw/abstract", "d"),
                 record("abstract-test", "other.csv", "e"))
        facts, skipped = provenance.read_facts(self.root)
        files, index = local_data._source_files(facts)
        self.assertEqual([(f.sha256[0], f.url, f.owner_supplied) for f in files],
                         [("a", f"{CDN}/a.zip", False), ("b", f"{CDN}/b.zip", True)])
        self.assertEqual((index.sha256, skipped), ("d" * 64, False))

    def test_records_in_another_format_are_left_out(self) -> None:
        good = record(DIRECT, f"{CDN}/a.zip")
        manifest(self.root, "not json", "[1]", "[" * 100_000,
                 {**good, "sha256": "[x](https://example.invalid)"},
                 {**good, "sha256": 7}, {**good, "origin": ["x"]}, {**good, "source_id": ["x"]},
                 {**good, "retrieved_at": "yesterday"},
                 {**good, "origin": "https://example.invalid/a.zip"},
                 {**good, "origin": f"{CDN}/a b.zip"},
                 {**good, "origin": f"{CDN}/a\n.zip"})
        self.assertEqual(provenance.read_facts(self.root), ((), True))

    def test_no_manifest_and_unreadable_manifest(self) -> None:
        self.assertEqual(provenance.read_facts(self.root), ((), False))
        (self.root / "manifest.jsonl").write_bytes(b"\xff\xfe")
        self.assertEqual(provenance.read_facts(self.root), ((), True))


if __name__ == "__main__":
    unittest.main()

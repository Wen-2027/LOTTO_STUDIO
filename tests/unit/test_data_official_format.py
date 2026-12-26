"""Official file format: the empty states only (D-089).

The header is built from the product's layout; no row, archive or member name is made up.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.data import draws  # noqa: E402


class CellShapeTest(unittest.TestCase):
    def test_header_only_and_empty_files(self) -> None:
        header = (",".join(draws.CANONICAL) + "\n").encode("utf-8-sig")
        self.assertTrue(draws.read_csv(header).empty)
        with self.assertRaises(draws.DataError):
            draws.read_csv(b"")


if __name__ == "__main__":
    unittest.main()

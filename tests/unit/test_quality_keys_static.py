"""STATIC (D-089: running the corroborated-join branch needs draw data): the key that carries
the D-052 label is spelled the same where quality writes it and where tools read it."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KEY = "corroborated_boundaries"
# How often each file names the key: one misspelled use lowers its count.
USES = {
    "src/lotto_studio/data/quality.py": 2,
    "scripts/research_check.py": 1,
    "scripts/owner_acceptance.py": 2,
    "src/lotto_studio/ui/local_data.py": 2,
}


class CorroboratedKeyTest(unittest.TestCase):
    def test_writer_and_readers_name_the_same_key(self) -> None:
        for name, uses in USES.items():
            with self.subTest(file=name):
                tree = ast.parse((ROOT / name).read_text("utf-8"))
                self.assertEqual(sum(1 for n in ast.walk(tree)
                                     if isinstance(n, ast.Constant) and n.value == KEY), uses)


if __name__ == "__main__":
    unittest.main()

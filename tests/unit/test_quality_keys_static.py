"""STATIC (D-089: running the corroborated-join branch needs draw data): the key that carries
the D-052 label is spelled the same where quality writes it and where tools read it."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KEY = "corroborated_boundaries"
FILES = ("src/lotto_studio/data/quality.py", "scripts/research_check.py",
         "scripts/owner_acceptance.py", "src/lotto_studio/ui/local_data.py")


class CorroboratedKeyTest(unittest.TestCase):
    def test_writer_and_readers_name_the_same_key(self) -> None:
        for name in FILES:
            with self.subTest(file=name):
                tree = ast.parse((ROOT / name).read_text("utf-8"))
                strings = [n.value for n in ast.walk(tree)
                           if isinstance(n, ast.Constant) and isinstance(n.value, str)]
                self.assertIn(KEY, strings)
                self.assertEqual([s for s in strings
                                  if s.startswith("corrob") and " " not in s and s != KEY
                                  and s.endswith("boundaries")], [])


if __name__ == "__main__":
    unittest.main()

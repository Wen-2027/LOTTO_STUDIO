"""Store check on the Owner's PC: the static part only (D-089).

The fake GitHub, its repositories and tokens are preserved, not run.
"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class CheckStoreTest(unittest.TestCase):
    def test_needs_no_installed_packages(self) -> None:
        text = (ROOT / "deploy" / "nas" / "owner_pc.py").read_text("utf-8")
        for name in ("cryptography", "pandas", "githubstore", "bundle import"):
            self.assertNotIn(f"import {name}", text)
            self.assertNotIn(f"from {name}", text)


if __name__ == "__main__":
    unittest.main()

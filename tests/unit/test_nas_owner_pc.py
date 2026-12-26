"""Owner's PC tool: what runs without any made-up folder, key or snapshot (D-089)."""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class OwnerPcTest(unittest.TestCase):
    def test_needs_no_installed_packages(self) -> None:
        """The PC's plain Python runs it: pandas and the like must not be imported."""
        code = ("import sys;sys.path.insert(0,sys.argv[1]);import owner_pc;"
                "sys.exit(any(m in sys.modules for m in ('pandas','numpy')))")
        done = subprocess.run([sys.executable, "-c", code, str(ROOT / "deploy" / "nas")])
        self.assertEqual(done.returncode, 0)


if __name__ == "__main__":
    unittest.main()

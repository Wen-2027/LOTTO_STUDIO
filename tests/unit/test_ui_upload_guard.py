"""上傳總量防護（內部介面，Streamlit 升版時須仍通過）。"""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]



class UploadGuardWiringTest(unittest.TestCase):
    def test_entry_point_installs_guard(self) -> None:
        """以全新直譯器執行入口腳本。"""
        code = (
            "from streamlit.testing.v1 import AppTest\n"
            "AppTest.from_file('streamlit_app.py', default_timeout=60).run()\n"
            "from streamlit.runtime.memory_uploaded_file_manager import MemoryUploadedFileManager as M\n"
            "assert getattr(M, '_lotto_upload_guard', False)\n"
        )
        done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                              text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()

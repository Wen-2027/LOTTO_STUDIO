"""上傳總量防護（內部介面，Streamlit 升版時須仍通過）。"""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from starlette.exceptions import HTTPException  # noqa: E402
from streamlit.runtime.memory_uploaded_file_manager import MemoryUploadedFileManager  # noqa: E402
from streamlit.runtime.uploaded_file_manager import UploadedFileRec  # noqa: E402

from lotto_studio.ui import upload_guard as guard  # noqa: E402


def rec(file_id: str, size: int, name: str = "", kind: str = "") -> UploadedFileRec:
    return UploadedFileRec(file_id=file_id, name=name, type=kind, data=b"x" * size)


class UploadGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        guard.install()
        guard.install()  # 重複安裝須無副作用
        self.manager = MemoryUploadedFileManager("/_stcore/upload_file")

    def assert_rejected(self, session: str, file: UploadedFileRec) -> None:
        with self.assertRaises(HTTPException) as caught:
            self.manager.add_file(session, file)
        self.assertEqual(caught.exception.status_code, 413)
        self.assertEqual(self.manager.get_files(session, [file.file_id]), [])

    def stored(self, session: str, *ids: str) -> list[str]:
        return [f.file_id for f in self.manager.get_files(session, list(ids))]

    def test_session_bytes_cap_evicts_own_oldest(self) -> None:
        self.manager.add_file("s", rec("a", 900_000, name="a.csv", kind="text/csv"))
        self.manager.add_file("s", rec("b", 900_000, name="b.csv", kind="text/csv"))
        self.manager.add_file("s", rec("c", 900_000, name="c.csv", kind="text/csv"))
        self.assertEqual(self.stored("s", "a", "b", "c"), ["b", "c"])

    def test_session_file_count_evicts_oldest(self) -> None:
        ids = [str(index) for index in range(guard.SESSION_MAX_FILES + 3)]
        for file_id in ids:
            self.manager.add_file("s", rec(file_id, 0))
        self.assertEqual(self.stored("s", *ids), ids[-guard.SESSION_MAX_FILES:])

    def test_oversized_file_rejected_and_others_kept(self) -> None:
        self.manager.add_file("s", rec("keep", 10))
        self.assert_rejected("s", rec("a", 0, name="n" * (guard.SESSION_MAX_BYTES + 1)))
        self.assertEqual(self.stored("s", "keep"), ["keep"])

    def test_global_cap_spans_sessions_and_keeps_own_files(self) -> None:
        self.manager.add_file("mine", rec("keep", 10))
        for index in range(guard.GLOBAL_MAX_BYTES // 1_000_000 - 1):
            self.manager.add_file(f"s{index}", rec("a", 1_000_000))
        self.assert_rejected("mine", rec("big", 1_000_000))
        self.assertEqual(self.stored("mine", "keep"), ["keep"])
        self.manager.remove_session_files("s0")
        self.manager.add_file("mine", rec("big", 900_000))

    def test_global_file_count_cap(self) -> None:
        for index in range(guard.GLOBAL_MAX_FILES):
            self.manager.add_file(f"s{index}", rec("a", 0))
        self.assert_rejected("new", rec("a", 0))


class UploadGuardWiringTest(unittest.TestCase):
    def test_entry_point_installs_guard(self) -> None:
        """以全新直譯器執行入口腳本，避免被本檔的 install() 汙染。"""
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

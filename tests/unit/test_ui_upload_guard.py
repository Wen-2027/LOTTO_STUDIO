"""上傳總量防護（內部介面，Streamlit 升版時須仍通過）。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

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

    def test_session_bytes_cap_and_release(self) -> None:
        self.manager.add_file("s", rec("a", 1_000_000))
        self.manager.add_file("s", rec("b", 1_000_000))
        self.assert_rejected("s", rec("c", 1))
        self.manager.add_file("s", rec("a", 1_000_000))  # 覆蓋同一檔不重複計量
        self.manager.remove_file("s", "a")
        self.manager.add_file("s", rec("c", 1))

    def test_empty_files_hit_count_cap(self) -> None:
        for index in range(guard.SESSION_MAX_FILES):
            self.manager.add_file("s", rec(str(index), 0))
        self.assert_rejected("s", rec("extra", 0))

    def test_long_name_counts(self) -> None:
        self.assert_rejected("s", rec("a", 0, name="n" * (guard.SESSION_MAX_BYTES + 1)))

    def test_global_cap_spans_sessions(self) -> None:
        for index in range(guard.GLOBAL_MAX_BYTES // 1_000_000):
            self.manager.add_file(f"s{index}", rec("a", 1_000_000))
        self.assert_rejected("new", rec("a", 1))
        self.manager.remove_session_files("s0")
        self.manager.add_file("new", rec("a", 1_000_000))

    def test_global_file_count_cap(self) -> None:
        for index in range(guard.GLOBAL_MAX_FILES):
            self.manager.add_file(f"s{index}", rec("a", 0))
        self.assert_rejected("new", rec("a", 0))


if __name__ == "__main__":
    unittest.main()

"""上傳總量防護。

Streamlit 把上傳檔留在記憶體，直到用戶端刪除或工作階段結束，框架沒有總量上限。
此處包住 `MemoryUploadedFileManager.add_file`（內部介面，版本鎖定於 requirements.txt，
由 tests/unit/test_ui_upload_guard.py 守住）。

限制：第一次腳本執行後才生效；生效前已存入的檔案仍計入總量。
"""
from __future__ import annotations

import threading

from starlette.exceptions import HTTPException
from streamlit.runtime.memory_uploaded_file_manager import MemoryUploadedFileManager
from streamlit.runtime.uploaded_file_manager import UploadedFileRec

SESSION_MAX_BYTES = 2_000_000
SESSION_MAX_FILES = 10
GLOBAL_MAX_BYTES = 50_000_000
GLOBAL_MAX_FILES = 1_000

_MARK = "_lotto_upload_guard"
_install_lock = threading.Lock()


def _cost(file: UploadedFileRec) -> int:
    """檔案佔用量：內容加上用戶端可控的 file_id、檔名與型別字串。"""
    return len(file.data) + len(file.file_id) + len(file.name) + len(file.type)


def install() -> None:
    """安裝防護；重複呼叫不會重複包裝。

    單一工作階段超量時淘汰自己最舊的檔案（切頁後前端不送刪除，舊檔會殘留）；
    單檔超過階段上限或全域超量時以 HTTP 413 拒絕，且不動任何既有檔案。
    """
    with _install_lock:
        if getattr(MemoryUploadedFileManager, _MARK, False):
            return
        original = MemoryUploadedFileManager.add_file
        # 「檢查後寫入」須為原子操作。期間的刪除只會讓總量變小。
        add_lock = threading.Lock()

        def add_file(self: MemoryUploadedFileManager, session_id: str, file: UploadedFileRec) -> None:
            with add_lock:
                own: list[tuple[str, int]] = []  # 依存入順序，最舊在前
                other_bytes = other_files = 0
                with self._lock:
                    for owner, files in self.file_storage.items():
                        for file_id, stored in files.items():
                            if owner != session_id:
                                other_bytes += _cost(stored)
                                other_files += 1
                            elif file_id != file.file_id:  # 同 id 即將被覆蓋
                                own.append((file_id, _cost(stored)))
                new = _cost(file)
                own_bytes = sum(size for _, size in own)
                evict = 0
                while evict < len(own) and (
                    own_bytes + new > SESSION_MAX_BYTES or len(own) - evict >= SESSION_MAX_FILES
                ):
                    own_bytes -= own[evict][1]
                    evict += 1
                if (
                    new > SESSION_MAX_BYTES
                    or other_bytes + own_bytes + new > GLOBAL_MAX_BYTES
                    or other_files + len(own) - evict >= GLOBAL_MAX_FILES
                ):
                    raise HTTPException(status_code=413, detail="Upload quota exceeded")
                for file_id, _ in own[:evict]:
                    self.remove_file(session_id, file_id)
                original(self, session_id, file)

        MemoryUploadedFileManager.add_file = add_file  # type: ignore[method-assign]
        setattr(MemoryUploadedFileManager, _MARK, True)

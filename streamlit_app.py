"""Streamlit entry point (ARCHITECTURE 3)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from lotto_studio.ui import upload_guard  # noqa: E402

# 須在匯入重型模組前安裝，縮短冷啟動期間沒有上限的空窗。
upload_guard.install()

from lotto_studio.ui.app import main  # noqa: E402

main()

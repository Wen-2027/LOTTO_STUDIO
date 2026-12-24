"""Streamlit entry point (ARCHITECTURE 3)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from lotto_studio.ui.app import main  # noqa: E402

main()

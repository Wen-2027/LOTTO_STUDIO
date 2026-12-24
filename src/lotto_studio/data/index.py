"""Parser for the dataset 72921 download-link index.

Column names come from the dataset metadata (resourceField). The CSV itself has
NOT been read yet, so any header mismatch is an error, never guessed around.
"""
from __future__ import annotations

import io
import urllib.parse

import pandas as pd

from .fetch import ALLOWED_HOSTS

COLUMNS: tuple[str, ...] = ("資料所屬年度", "檔案名稱", "下載連結", "發行屆次", "發行機構")


def parse_index(raw: bytes) -> pd.DataFrame:
    """Return the index rows plus ``host`` and ``downloadable`` columns."""
    try:
        frame = pd.read_csv(io.BytesIO(raw), dtype="string", encoding="utf-8-sig",
                            keep_default_na=False)
    except (UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise ValueError(f"index is not a readable UTF-8 CSV: {exc}") from exc
    frame.columns = frame.columns.str.strip()
    missing = [c for c in COLUMNS if c not in frame.columns]
    if missing:
        raise ValueError(f"index columns missing {missing}; found {list(frame.columns)}")
    if frame.empty:
        raise ValueError("index has no rows")
    links = frame["下載連結"].str.strip()
    frame["host"] = links.map(_host).astype("string")
    https = links.str.lower().str.startswith("https://")
    frame["downloadable"] = https & frame["host"].isin(ALLOWED_HOSTS)
    return frame


def _host(url: str) -> str:
    try:
        return urllib.parse.urlsplit(url).hostname or ""
    except ValueError:
        return ""

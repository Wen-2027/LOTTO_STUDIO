"""Parser for the dataset 72921 download-link index.

Accepts the agency CSV or the data.gov.tw platform copy (JSON array). Column
names come from the dataset metadata; the JSON copy was read on 2026-12-24, the
agency CSV has not been. Any mismatch is an error, never guessed around.
"""
from __future__ import annotations

import io
import json
import urllib.parse

import pandas as pd

from .fetch import AccessDenied, check_url

COLUMNS: tuple[str, ...] = ("資料所屬年度", "檔案名稱", "下載連結", "發行屆次", "發行機構")


def parse_index(raw: bytes) -> pd.DataFrame:
    """Return the index rows plus ``host`` and ``downloadable`` columns."""
    try:
        if raw.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"["):
            frame = _from_json(raw)
        else:
            frame = pd.read_csv(io.BytesIO(raw), dtype="string", encoding="utf-8-sig",
                                keep_default_na=False)
    except (UnicodeDecodeError, json.JSONDecodeError,
            pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise ValueError(f"index is not a readable UTF-8 CSV or JSON: {exc}") from exc
    frame.columns = frame.columns.str.strip()
    missing = [c for c in COLUMNS if c not in frame.columns]
    if missing:
        raise ValueError(f"index columns missing {missing}; found {list(frame.columns)}")
    if frame.empty:
        raise ValueError("index has no rows")
    links = frame["下載連結"].str.strip()
    frame["host"] = links.map(_host).astype("string")
    frame["downloadable"] = links.map(_downloadable).astype(bool)
    return frame


def _from_json(raw: bytes) -> pd.DataFrame:
    """Array of flat objects with identical keys and string values only."""
    records = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(records, list) or not records:
        raise ValueError("index JSON must be a non-empty array")
    if not all(isinstance(r, dict) and r.keys() == records[0].keys()
               and all(isinstance(v, str) for v in r.values()) for r in records):
        raise ValueError("index JSON must be an array of uniform string objects")
    return pd.DataFrame(records, dtype="string")


def parse_year_link(raw: bytes, year: int) -> str | None:
    """The authorised link of one ROC year in the agency's API answer; None if not listed."""
    try:
        records = json.loads(raw.decode("utf-8-sig"))
    except ValueError as exc:  # JSON and Unicode errors
        raise ValueError(f"year index is not readable JSON: {exc}") from exc
    if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
        raise ValueError("year index must be an array of objects")
    links = {str(r.get("dUrl", "")).strip() for r in records if str(r.get("sYear")) == str(year)}
    if len(links) > 1:
        raise ValueError(f"year index lists {len(links)} different links for {year}")
    return check_url(links.pop()) if links else None


def _downloadable(url: str) -> bool:
    try:
        check_url(url)
    except (AccessDenied, ValueError):
        return False
    return True


def _host(url: str) -> str:
    try:
        return urllib.parse.urlsplit(url).hostname or ""
    except ValueError:
        return ""

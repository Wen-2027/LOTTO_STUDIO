"""Private draw data on the user's own computer (T-45). Read-only, offline.

Active only when ENV_VAR names a data directory (the --data-dir of scripts/data_cli.py);
no default path is ever looked at. Even then nothing is read unless the server is
bound to a loopback address (server.address), so other machines cannot see it.
All checks are the data and domain modules' own.
Nothing is cached or written, and every failure becomes "no data" plus a reason.
The reason never contains the directory path or file contents.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import streamlit as st

from ..domain.models import Draw, RequestError, history_hash, parse_request

ENV_VAR = "LOTTO_STUDIO_DATA_DIR"
LOOPBACK = ("localhost", "127.0.0.1", "::1")
NOT_LOOPBACK = ("只在伺服器限定本機位址時載入（server.address 須為 localhost、127.0.0.1 或 ::1）。"
                "請用 `streamlit run streamlit_app.py --server.address localhost` 啟動。")
_UTC_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_INDEX_SOURCE = "data.gov.tw:72921:index"  # manifest id of the saved link list (data.update)


@dataclass(frozen=True)
class SourceFile:
    """One manifest.jsonl record that passed the format checks."""
    sha256: str
    url: str
    time: str  # UTC; import time when handed over by hand, else retrieval time
    owner_supplied: bool = False  # the url is then only claimed


@dataclass(frozen=True)
class Health:
    """Health report of one game's observation file (SPEC 8), or `problem` and nothing else.

    Unlike LocalData it is filled in even when no verified segment exists.
    """
    status: tuple[str, ...] = ()  # quality.assess flags, or ("OK",)
    rows: int = 0                 # periods outside quarantine
    verified_rows: int = 0        # ... inside verified segments
    single_source_rows: int = 0
    owner_supplied_rows: int = 0
    missing_extra: int = 0
    earliest: str = ""
    latest: str = ""
    years: tuple[int, ...] = ()   # ROC years that have a period, quarantined ones included
    missing: tuple[str, ...] | None = None  # None: period format gives no sequence
    unverified_boundaries: tuple[int, ...] | None = None  # ROC years not officially verified
    corroborated_boundaries: tuple[int, ...] = ()  # ... of those, joined anyway (D-052)
    segments: tuple[dict[str, Any], ...] = ()
    quarantined_periods: tuple[str, ...] = ()
    integrity_errors: tuple[str, ...] = ()
    sources: tuple[tuple[str, int], ...] = ()  # (source id, observation rows)
    dataset_72921: bool = False   # some rows come from the files linked by dataset 72921
    other_rows: int = 0           # observation rows from any other source
    imported: tuple[str, ...] = ()  # import times (UTC) of the dataset 72921 rows, ascending
    downloaded: bool = False      # some of those rows come from a direct download
    files: tuple[SourceFile, ...] = ()  # their yearly files, as recorded in manifest.jsonl
    index_file: SourceFile | None = None  # latest saved link list of dataset 72921
    manifest_skipped: bool = False  # manifest.jsonl or some records of it could not be used
    calendar_version: str = ""
    notes: tuple[str, ...] = ()
    problem: str = ""


@dataclass(frozen=True)
class LocalData:
    """Latest verified segment of one game, or `problem` and nothing else."""
    history: tuple[dict[str, Any], ...] = ()  # SPEC 5.1 history items, oldest first
    draws: tuple[Draw, ...] = ()  # the same segment as parsed draws (statistics, back-test)
    history_hash: str = ""
    first_period: str = ""
    last_period: str = ""
    last_date: str = ""
    stale: bool = False
    newer_unverified: bool = False  # later rows exist that are not in the segment
    notes: tuple[str, ...] = ()  # rights / origin notes of the health report
    corroborated_boundaries: tuple[int, ...] = ()  # those inside this segment (D-052)
    problem: str = ""


class _Unusable(Exception):
    """Message is shown to the user."""


def configured() -> str:
    """The directory named by the user, or "" when the feature is off."""
    return os.environ.get(ENV_VAR, "").strip()


def current(game: str) -> LocalData | None:
    """None when not configured. Reads the file again on every call."""
    root = configured()
    if not root:
        return None
    if st.get_option("server.address") not in LOOPBACK:  # unset means all interfaces
        return LocalData(problem=NOT_LOOPBACK)
    return load(root, game)


def current_health(game: str) -> Health | None:
    """Same rules as current()."""
    root = configured()
    if not root:
        return None
    if st.get_option("server.address") not in LOOPBACK:
        return Health(problem=NOT_LOOPBACK)
    return load_health(root, game)


def load(root: str, game: str) -> LocalData:
    """Never raises."""
    result, problem = _guarded(_read, root, game)
    return LocalData(problem=problem) if result is None else result


def load_health(root: str, game: str) -> Health:
    """Never raises."""
    result, problem = _guarded(_read_health, root, game)
    return Health(problem=problem) if result is None else result


def _guarded(read: Callable[[Path, str], Any], root: str, game: str) -> tuple[Any, str]:
    """(result, "") or (None, reason to show)."""
    # imported here so that an unconfigured app never loads the data modules
    from ..data.draws import DataError

    try:
        return read(Path(root).expanduser(), game), ""
    except _Unusable as exc:
        return None, str(exc)
    except DataError as exc:
        kind = "內容雜湊不符" if "row hashes" in str(exc) else "檔案格式不符"
        return None, f"壞檔：{kind}。"
    except RequestError:
        return None, "壞檔：開獎資料內容未通過格式檢查。"
    except OSError:
        return None, "資料檔無法讀取。"
    except Exception:  # boundary: a damaged private file must never reach the page
        return None, "壞檔：內容無法解讀。"


def _assess(root: Path, game: str) -> tuple[Any, Any, dict[str, Any]]:
    """(observations, resolved, health report) of one game's observation file."""
    from ..data import draws, quality

    if not root.is_dir():
        raise _Unusable(f"找不到環境變數 {ENV_VAR} 指定的資料目錄。")
    name = f"observations/draws_{game}.csv"
    path = root / name
    if not path.is_file():
        raise _Unusable(f"資料目錄內缺少 {name}。")
    observations = draws.load_canonical(path.read_bytes())  # verifies every row hash
    if observations.empty:
        raise _Unusable("資料檔沒有任何期別。")
    if set(observations["game"]) != {game}:
        raise _Unusable("壞檔：資料檔含有其他彩種的列。")
    resolved, report = quality.assess(observations)
    return observations, resolved, report


def _read_manifest(root: Path) -> tuple[tuple[SourceFile, ...], SourceFile | None, bool]:
    """(yearly files, latest link list, something skipped). Records are not trusted."""
    from ..data import fetch, quality

    try:
        lines = (root / "manifest.jsonl").read_text("utf-8").splitlines()
    except FileNotFoundError:
        return (), None, False
    except (OSError, UnicodeError):
        return (), None, True
    files: dict[tuple[str, bool], SourceFile] = {}
    index, skipped = None, False
    for line in filter(None, lines):
        try:
            entry = json.loads(line)
            source_id, url = entry["source_id"], entry["origin"]
            digest, time = entry["sha256"], entry["retrieved_at"]
            source = quality.SOURCES.get(source_id)
            yearly = getattr(source, "origin", "") == "tlc:72921"
            if not yearly and source_id != _INDEX_SOURCE:
                continue
            owner = yearly and source.claimed_origin
            if "!" in url and url.partition("!")[0].isalnum():
                continue  # a file unpacked from a yearly ZIP, not a source file
            url = url.removeprefix("owner_supplied:") if owner else url
            host = fetch.CDN_HOST if yearly else "data.gov.tw"
            if not (url.startswith(f"https://{host}/") and len(url) <= 300 and url.isprintable()
                    and " " not in url and _SHA256.fullmatch(digest)
                    and _UTC_TIME.fullmatch(time)):
                raise ValueError("record not in the expected format")
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            skipped = True
            continue
        record = SourceFile(digest, url, time, owner)
        if yearly:
            files.setdefault((digest, owner), record)
        elif index is None or time >= index.time:
            index = record
    return tuple(sorted(files.values(), key=lambda f: (f.url, f.time))), index, skipped


def _read_health(root: Path, game: str) -> Health:
    from ..data import quality

    observations, _, report = _assess(root, game)
    sources = observations["source_id"].astype("string").fillna("").value_counts()
    years = {int(p[:-6]) for p in observations["period"].astype("string").fillna("")
             if len(p) == 9 and p.isascii() and p.isdigit()}
    missing, boundaries = report["missing"], report["unverified_boundaries"]
    linked = [k for k in sources.index
              if getattr(quality.SOURCES.get(str(k)), "origin", "") == "tlc:72921"]
    rows_72921 = observations[observations["source_id"].isin(linked)]
    imported = sorted(t for t in rows_72921["retrieved_at"].astype("string").fillna("")
                      if _UTC_TIME.fullmatch(t))
    files, index_file, skipped = _read_manifest(root) if linked else ((), None, False)
    return Health(
        status=tuple(report["status"]), rows=int(report["rows"]),
        verified_rows=int(report["verified_rows"]),
        single_source_rows=int(report["single_source_rows"]),
        owner_supplied_rows=int(report["owner_supplied_rows"]),
        missing_extra=int(report["missing_extra"]),
        earliest=report["earliest"] or "" if report["rows"] else "",
        latest=report["latest"] or "" if report["rows"] else "",
        years=tuple(sorted(years)),
        missing=None if missing is None else tuple(missing),
        unverified_boundaries=None if boundaries is None else tuple(boundaries),
        corroborated_boundaries=tuple(report.get("corroborated_boundaries", ())),
        segments=tuple(report["segments"]),
        quarantined_periods=tuple(report["quarantined_periods"]),
        integrity_errors=tuple(report["integrity_errors"]),
        sources=tuple(sorted((str(k), int(v)) for k, v in sources.items())),
        dataset_72921=bool(linked), other_rows=len(observations) - len(rows_72921),
        imported=tuple(imported),
        downloaded=any(not quality.SOURCES[str(k)].claimed_origin for k in linked),
        files=files, index_file=index_file, manifest_skipped=skipped,
        calendar_version=str(report["calendar_version"]), notes=tuple(report["notes"]))


def _read(root: Path, game: str) -> LocalData:
    import pandas as pd

    from ..data import draws

    observations, resolved, report = _assess(root, game)
    if not report["segments"]:
        raise _Unusable("沒有已驗證的連續區段。")
    segment = report["segments"][-1]
    first, last = segment["first_period"], segment["last_period"]
    rows = resolved.clean[resolved.clean["period"].between(first, last)]
    if len(rows) != segment["rows"]:
        raise _Unusable("壞檔：最新區段的期別不一致。")
    history = [{
        "period": str(row.period), "date": str(row.draw_date),
        "main": [int(getattr(row, m)) for m in draws.MAIN],
        "extra": None if pd.isna(row.extra) else int(row.extra),
    } for row in rows.itertuples(index=False)]
    # the request contract is the final check, so the engine cannot reject this history
    parsed = parse_request({"game": game, "m": 1, "history": history})
    newer = (observations["period"] > last) | (observations["draw_date"] > segment["last_date"])
    corroborated = tuple(y for y in report.get("corroborated_boundaries", ())
                         if int(first[:-6]) <= y < int(last[:-6]))
    return LocalData(
        history=tuple(history), draws=parsed.history,
        history_hash=history_hash(parsed.history),
        first_period=first, last_period=last, last_date=segment["last_date"],
        stale="STALE" in report["status"], newer_unverified=bool(newer.any()),
        notes=tuple(report["notes"]), corroborated_boundaries=corroborated)

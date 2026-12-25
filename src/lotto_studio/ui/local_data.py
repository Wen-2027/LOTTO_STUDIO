"""Private draw data for the pages: on this computer (T-45) or a stored bundle (T-81).

Local: ENV_VAR names a data directory (the --data-dir of scripts/data_cli.py);
no default path is ever looked at. Even then nothing is read unless the server is
bound to a loopback address (server.address), so other machines cannot see it.

Bundle: BUNDLE_ENV_VAR names the directory of an encrypted bundle; it takes the
place of the local directory, which is then never read. Nothing is opened unless
owner_gate passes. KEY_ENV_VAR holds the key and FLOOR_ENV_VAR names the not_before
file, the only thing ever written; decrypted data stays in memory.

All checks are the data and domain modules' own. Nothing is cached, and every
failure becomes "no data" plus a reason. The reason never contains a path, the key
or file contents.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import streamlit as st

from ..domain.models import Draw, RequestError, history_hash, parse_request
from . import owner_gate

ENV_VAR = "LOTTO_STUDIO_DATA_DIR"
BUNDLE_ENV_VAR = "LOTTO_STUDIO_BUNDLE_DIR"
KEY_ENV_VAR = "LOTTO_BUNDLE_KEY"  # the name scripts/data_cli.py publish uses
FLOOR_ENV_VAR = "LOTTO_STUDIO_BUNDLE_FLOOR"
# by exception class name of data.bundle and data.reader
REFUSALS = {
    "BadKey": "未設定資料包金鑰，或金鑰格式不符。",
    "NoFloor": "資料包時間下限（not_before）未設定或無法讀寫，不載入。",
    "NoBundle": "找不到資料包。",
    "AuthenticationFailed": "資料包驗證失敗：金鑰錯誤或內容遭改動。",
    "StaleBundle": "資料包早於已接受的版本，拒絕載入。",
    "FutureBundle": "資料包建立時間超前目前時間，拒絕載入。",
}
FLOOR_IN_STORE = "時間下限檔不可放在資料包目錄內，拒絕載入。"
LOOPBACK = ("localhost", "127.0.0.1", "::1")
NOT_LOOPBACK = ("只在伺服器限定本機位址時載入（server.address 須為 localhost、127.0.0.1 或 ::1）。"
                "請用 `streamlit run streamlit_app.py --server.address localhost` 啟動。")
_UTC_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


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


def remote() -> bool:
    """True when the data comes from an encrypted bundle, behind the owner gate."""
    return bool(os.environ.get(BUNDLE_ENV_VAR, "").strip())


def configured() -> str:
    """The bundle or data directory named by the user, or "" when both features are off."""
    return (os.environ.get(BUNDLE_ENV_VAR, "").strip()
            or os.environ.get(ENV_VAR, "").strip())


def label() -> str:
    """What the pages call the data."""
    return "遠端資料" if remote() else "本機資料"


def current(game: str) -> LocalData | None:
    """None when not configured. Reads the file again on every call."""
    root = configured()
    if not root:
        return None
    if remote():
        result, problem = _from_bundle(
            lambda opened: _read(opened.members[_member(game)], game))
        return LocalData(problem=problem) if result is None else result
    if st.get_option("server.address") not in LOOPBACK:  # unset means all interfaces
        return LocalData(problem=NOT_LOOPBACK)
    return load(root, game)


def current_health(game: str) -> Health | None:
    """Same rules as current()."""
    root = configured()
    if not root:
        return None
    if remote():
        result, problem = _from_bundle(lambda opened: _read_health(
            opened.members[_member(game)],
            lambda: (opened.sources, opened.sources_skipped), game))
        return Health(problem=problem) if result is None else result
    if st.get_option("server.address") not in LOOPBACK:
        return Health(problem=NOT_LOOPBACK)
    return load_health(root, game)


def load(root: str, game: str) -> LocalData:
    """Never raises."""
    result, problem = _guarded(lambda: _read(_file(Path(root).expanduser(), game), game))
    return LocalData(problem=problem) if result is None else result


def load_health(root: str, game: str) -> Health:
    """Never raises."""
    def work() -> Health:
        from ..data import provenance

        path = Path(root).expanduser()
        return _read_health(_file(path, game), lambda: provenance.read_facts(path), game)

    result, problem = _guarded(work)
    return Health(problem=problem) if result is None else result


def _from_bundle(read: Callable[[Any], Any]) -> tuple[Any, str]:
    """_guarded() on the opened bundle. The owner gate comes before anything is read."""
    problem = owner_gate.reason()
    if not problem:
        opened, problem = _guarded(_open_bundle)
        if opened is not None:
            return _guarded(lambda: read(opened))
    _forget()
    return None, problem


def _open_bundle() -> Any:
    from ..data import blobstore, bundle, reader

    root = Path(os.environ[BUNDLE_ENV_VAR].strip()).expanduser()
    floor_path = Path(os.environ.get(FLOOR_ENV_VAR, "").strip()).expanduser()
    if floor_path.resolve().is_relative_to(root.resolve()):
        raise _Unusable(FLOOR_IN_STORE)  # restoring the store would roll back both
    store = blobstore.DirectoryStore(root)
    floor = reader.FloorFile(floor_path)
    try:
        return reader.open_bundle(store, os.environ.get(KEY_ENV_VAR, ""), floor)
    except bundle.BundleError as exc:
        raise _Unusable(REFUSALS.get(type(exc).__name__, "資料包格式不符，拒絕載入。")) from None


def _forget() -> None:
    """Without the bundle, drop this session's results computed from its draws."""
    last = st.session_state.get("last_result")
    if last and "history" in last[0]:
        del st.session_state["last_result"]
    st.session_state.pop("backtest_result", None)
    cache = st.session_state.get("pass_cache", {})
    for key in [k for k in cache if not k.endswith("}")]:  # settings JSON + data hash
        del cache[key]


def _guarded(work: Callable[[], Any]) -> tuple[Any, str]:
    """(result, "") or (None, reason to show)."""
    # imported here so that an unconfigured app never loads the data modules
    from ..data.draws import DataError

    try:
        return work(), ""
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


def _member(game: str) -> str:
    return f"observations/draws_{game}.csv"


def _file(root: Path, game: str) -> bytes:
    if not root.is_dir():
        raise _Unusable(f"找不到環境變數 {ENV_VAR} 指定的資料目錄。")
    path = root / _member(game)
    if not path.is_file():
        raise _Unusable(f"資料目錄內缺少 {_member(game)}。")
    return path.read_bytes()


def _assess(content: bytes, game: str) -> tuple[Any, Any, dict[str, Any]]:
    """(observations, resolved, health report) of one game's observation file."""
    from ..data import draws, quality

    observations = draws.load_canonical(content)  # verifies every row hash
    if observations.empty:
        raise _Unusable("資料檔沒有任何期別。")
    if set(observations["game"]) != {game}:
        raise _Unusable("壞檔：資料檔含有其他彩種的列。")
    resolved, report = quality.assess(observations)
    return observations, resolved, report


def _source_files(facts: Any) -> tuple[tuple[SourceFile, ...], SourceFile | None]:
    """(yearly files, latest link list) of already validated data.provenance facts."""
    from ..data import provenance, quality

    files, index = [], None
    for f in facts:
        if f.source_id == provenance.INDEX_SOURCE:
            index = SourceFile(f.sha256, f.url, f.time)
        else:
            owner = quality.SOURCES[f.source_id].claimed_origin
            files.append(SourceFile(f.sha256, f.url, f.time, owner))
    return tuple(sorted(files, key=lambda f: (f.url, f.time))), index


def _read_health(content: bytes, facts: Callable[[], tuple[Any, bool]], game: str) -> Health:
    from ..data import quality

    observations, _, report = _assess(content, game)
    sources = observations["source_id"].astype("string").fillna("").value_counts()
    years = {int(p[:-6]) for p in observations["period"].astype("string").fillna("")
             if len(p) == 9 and p.isascii() and p.isdigit()}
    missing, boundaries = report["missing"], report["unverified_boundaries"]
    linked = [k for k in sources.index
              if getattr(quality.SOURCES.get(str(k)), "origin", "") == "tlc:72921"]
    rows_72921 = observations[observations["source_id"].isin(linked)]
    imported = sorted(t for t in rows_72921["retrieved_at"].astype("string").fillna("")
                      if _UTC_TIME.fullmatch(t))
    records, skipped = facts() if linked else ((), False)
    files, index_file = _source_files(records)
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


def _read(content: bytes, game: str) -> LocalData:
    import pandas as pd

    from ..data import draws

    observations, resolved, report = _assess(content, game)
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

"""Private draw data for the pages: on this computer (T-45) or a stored bundle (T-81).

Local: ENV_VAR names a data directory (the --data-dir of scripts/data_cli.py);
no default path is ever looked at. Even then nothing is read unless the server is
bound to a loopback address (server.address), so other machines cannot see it.

Bundle: an encrypted bundle takes the place of the local directory, which is then
never read. It is in the directory BUNDLE_ENV_VAR names, or in the private GitHub
repository REPO_ENV_VAR names (D-063; never both). Nothing is opened, and no request
is made, unless owner_gate passes. KEY_ENV_VAR holds the key; decrypted data stays
in memory. Directory: FLOOR_ENV_VAR names the not_before file, the only thing ever
written. Repository: TOKEN_ENV_VAR holds a read-only token and MIN_TIME_ENV_VAR the
fixed minimum time of a bundle; nothing is written.

All checks are the data and domain modules' own. Nothing read is cached here (the
repository store keeps ciphertext for a while), and every failure becomes "no data"
plus a reason. The reason never contains a path, the key, the token, the repository
name or file contents.
"""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timezone
from functools import partial
from pathlib import Path
from typing import Any, Callable

import streamlit as st

from ..domain.models import Draw, RequestError, history_hash, parse_request
from . import owner_gate

ENV_VAR = "LOTTO_STUDIO_DATA_DIR"
BUNDLE_ENV_VAR = "LOTTO_STUDIO_BUNDLE_DIR"
KEY_ENV_VAR = "LOTTO_BUNDLE_KEY"  # the name scripts/data_cli.py publish uses
FLOOR_ENV_VAR = "LOTTO_STUDIO_BUNDLE_FLOOR"
REPO_ENV_VAR = "LOTTO_STUDIO_BUNDLE_REPO"  # "owner/name"
TOKEN_ENV_VAR = "LOTTO_STUDIO_BUNDLE_REPO_TOKEN"
MIN_TIME_ENV_VAR = "LOTTO_STUDIO_BUNDLE_MIN_TIME"  # YYYY-MM-DDTHH:MM:SSZ
# by exception class name of data.bundle and data.reader
REFUSALS = {
    "BadKey": "未設定資料包金鑰，或金鑰格式不符。",
    "NoFloor": "資料包時間下限（not_before）未設定或無法讀寫，不載入。",
    "NoBundle": "找不到資料包。",
    "AuthenticationFailed": "資料包驗證失敗：金鑰錯誤或內容遭改動。",
    "StaleBundle": "資料包早於已接受的版本，拒絕載入。",
    "FutureBundle": "資料包建立時間超前目前時間，拒絕載入。",
}
# the private repository says more about some of these, and has refusals of its own
REPO_REFUSALS = {
    "BadRepoName": "資料庫名稱設定格式不符（應為「擁有者/名稱」），不載入。",
    "BadCredential": "未設定資料庫讀取權杖，或格式不符。",
    "BadMinTime": (f"未設定資料包最低時間（{MIN_TIME_ENV_VAR}），"
                   "格式不是 YYYY-MM-DDTHH:MM:SSZ，或早於 2026-12（年份須為西元），不載入。"),
    "NoBundle": "找不到資料包（尚未發布，或權杖無權讀取該資料庫）。",
    "StaleBundle": "資料包早於固定最低時間或本次執行已接受的版本，拒絕載入。",
    "StoreRefused": "資料庫拒絕讀取權杖（錯誤、過期、已撤銷或權限不足），不載入。",
    "StoreBusy": "資料庫要求暫緩請求，請稍後再試。",
    "StoreRedirected": "資料庫回應要求轉址，基於安全不跟隨，不載入。",
    "StoreUnavailable": "無法連線資料庫或其服務異常，請稍後再試。",
    "StoreAnsweredNo": "資料庫回應異常，不載入。",
}
BOTH_SOURCES = f"{BUNDLE_ENV_VAR} 與 {REPO_ENV_VAR} 不可同時設定，不載入。"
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
    latest_draw: dict[str, Any] = field(default_factory=dict)  # newest one outside quarantine
    stored_at: str = ""           # when the file with that draw was fetched (UTC)
    digest: str = ""              # SHA-256 of the observation file; `status` prints the same
    attempt_at: str = ""          # last automatic update (UTC), "" if none was logged ...
    attempt: str = ""             # ... how it ended (data.runs.WORDS) ...
    download_at: str = ""         # ... the last one whose files arrived ...
    success_at: str = ""          # ... and the last one where they also all passed
    overdue: tuple[str, ...] = ()  # draw dates that are due and not stored
    late: bool = False            # one of them has been due for more than a day
    run_missing: bool = False     # the last daily update left no record here
    next_update: str = ""         # UTC
    unconfirmed: int = 0          # minutes the kept bundle has gone without confirmation
    packed_at: str = ""           # bundle only: when it was made (UTC) ...
    packed_by: str = ""           # ... and by which commit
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


def _setting(name: str) -> str:
    return os.environ.get(name, "").strip()


def remote() -> bool:
    """True when the data comes from an encrypted bundle, behind the owner gate."""
    return bool(_setting(BUNDLE_ENV_VAR) or _setting(REPO_ENV_VAR))


def configured() -> str:
    """The bundle or data source named by the user, or "" when both features are off."""
    return _setting(BUNDLE_ENV_VAR) or _setting(REPO_ENV_VAR) or _setting(ENV_VAR)


def minimum_time() -> str:
    """The fixed minimum time when the bundle comes from the private repository, else ""."""
    return _setting(MIN_TIME_ENV_VAR) if _setting(REPO_ENV_VAR) else ""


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
            lambda opened, minutes: (_read(opened.members[_member(game)], game), minutes))
        if result is None:
            return LocalData(problem=problem)
        data, minutes = result
        return replace(data, notes=(unconfirmed_text(minutes), *data.notes)) if minutes else data
    if st.get_option("server.address") not in LOOPBACK:  # unset means all interfaces
        return LocalData(problem=NOT_LOOPBACK)
    return load(root, game)


def current_health(game: str) -> Health | None:
    """Same rules as current()."""
    root = configured()
    if not root:
        return None
    if remote():
        result, problem = _from_bundle(lambda opened, minutes: replace(_read_health(
            opened.members[_member(game)],
            lambda: (opened.sources, opened.sources_skipped), game, opened.run),
            packed_at=opened.created_at, packed_by=opened.code_sha, unconfirmed=minutes))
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
        from ..data import provenance, runs

        path = Path(root).expanduser()
        return _read_health(_file(path, game), lambda: provenance.read_facts(path), game,
                            runs.read_run(path))

    result, problem = _guarded(work)
    return Health(problem=problem) if result is None else result


def unconfirmed_text(minutes: int) -> str:
    return (f"同步失敗：目前連不上私人資料庫，顯示的是 {minutes:,} 分鐘前讀到的最後有效資料。")


def _from_bundle(read: Callable[[Any, int], Any]) -> tuple[Any, str]:
    """_guarded() on the opened bundle and its unconfirmed minutes. The owner gate comes
    before anything is read."""
    problem = owner_gate.reason()
    if not problem:
        opened, problem = _guarded(_open_bundle)
        if opened is not None:
            return _guarded(lambda: read(*opened))
    _forget()
    return None, problem


def _open_bundle() -> tuple[Any, int]:
    from ..data import blobstore, bundle, githubstore, reader

    directory, repo = _setting(BUNDLE_ENV_VAR), _setting(REPO_ENV_VAR)
    if directory and repo:
        raise _Unusable(BOTH_SOURCES)
    try:
        if repo:  # both settings are checked before anything goes online
            floor = reader.MemoryFloor(_setting(MIN_TIME_ENV_VAR))
            store = githubstore.GitHubReader(repo, os.environ.get(TOKEN_ENV_VAR, ""))
        else:
            root = Path(directory).expanduser()
            floor_path = Path(_setting(FLOOR_ENV_VAR)).expanduser()
            if floor_path.resolve().is_relative_to(root.resolve()):
                raise _Unusable(FLOOR_IN_STORE)  # restoring the store would roll back both
            store = blobstore.DirectoryStore(root)
            floor = reader.FloorFile(floor_path)
        opened = reader.open_bundle(store, os.environ.get(KEY_ENV_VAR, ""), floor)
        seconds = getattr(store, "unconfirmed", 0.0)
        return opened, max(1, round(seconds / 60)) if seconds else 0
    except bundle.BundleError as exc:
        texts = REFUSALS | REPO_REFUSALS if repo else REFUSALS
        raise _Unusable(texts.get(type(exc).__name__, "資料包格式不符，拒絕載入。")) from None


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


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _utc(moment: datetime | None) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if moment else ""


def _update_facts(dates: Any, game: str, run: Any) -> dict[str, Any]:
    """What is due and when the next update is, by the Owner's schedule (SPEC 8.5)."""
    from ..data import due, routine
    from ..data.schedule import CALENDARS

    now, calendar = _now(), CALENDARS[game]
    result = due.overdue(calendar, dates, now, routine.DRAW_TIME, routine.DELAY_HOURS,
                         expects=partial(routine.expects_draw, game, calendar,
                                         changes=run.changes[game]))
    attempt = (datetime.strptime(run.attempt_at, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=timezone.utc) if run.attempt_at else None)
    return {"attempt_at": run.attempt_at, "attempt": run.attempt,
            "download_at": run.download_at, "success_at": run.success_at,
            "overdue": tuple(d.isoformat() for d in result.overdue), "late": result.late,
            "run_missing": due.run_missing(result.overdue, attempt, now),
            "next_update": _utc(due.next_due(now, run.changes, (game,)))}


def _latest(observations: Any, clean: Any) -> dict[str, Any]:
    import pandas as pd

    from ..data import draws

    if clean.empty:
        return {}
    row = clean.loc[clean["period"].astype(str).idxmax()]
    stored = observations.loc[observations["period"] == row["period"], "retrieved_at"]
    times = sorted(t for t in stored.astype("string").fillna("") if _UTC_TIME.fullmatch(t))
    return {"latest_draw": {
        "period": str(row["period"]), "date": str(row["draw_date"]),
        "main": [int(row[m]) for m in draws.MAIN],
        "extra": None if pd.isna(row["extra"]) else int(row["extra"])},
        "stored_at": times[0] if times else ""}


def _read_health(content: bytes, facts: Callable[[], tuple[Any, bool]], game: str,
                 run: Any) -> Health:
    from ..data import quality

    observations, resolved, report = _assess(content, game)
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
        calendar_version=str(report["calendar_version"]), notes=tuple(report["notes"]),
        digest=hashlib.sha256(content).hexdigest(), **_latest(observations, resolved.clean),
        **_update_facts([date.fromisoformat(d) for d in resolved.clean["draw_date"]], game, run))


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

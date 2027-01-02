"""Private draw data for the pages: on this computer (T-45) or a remote bundle (T-81).

Local: ENV_VAR names a data directory (the --data-dir of scripts/data_cli.py);
no default path is ever looked at. Even then nothing is read unless the server is
bound to a loopback address (server.address), so other machines cannot see it.

Remote: the bundle this session's browser brought (remote.py) takes the place of the
local directory, which is then never read.

All checks are the data and domain modules' own. Within one script run (one_run) each
game's data is parsed once; nothing read is kept after the run or shared between
sessions. Every failure becomes "no data" plus a reason. The reason never contains a path, a
secret, the repository name or file contents.
"""
from __future__ import annotations

import hashlib
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Hashable, Iterator

import streamlit as st

from ..domain.models import Draw, RequestError, history_hash, parse_request
from . import deploy_data
from . import remote as remote_data

ENV_VAR = "LOTTO_STUDIO_DATA_DIR"
LOOPBACK = ("localhost", "127.0.0.1", "::1")
NOT_LOOPBACK = ("只在伺服器限定本機位址時載入（server.address 須為 localhost、127.0.0.1 或 ::1）。"
                "請用 `streamlit run streamlit_app.py --server.address localhost` 啟動。")
_UTC_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
# what this script run has parsed; None outside a run, where nothing is kept
_RUN: ContextVar[dict | None] = ContextVar("lotto_studio_run", default=None)


@contextmanager
def one_run() -> Iterator[None]:
    """One script run: what is parsed inside is reused until it ends, however it ends."""
    token = _RUN.set({})
    try:
        yield
    finally:
        _RUN.reset(token)


def _once(key: Hashable, make: Callable[[], Any]) -> Any:
    """make(), at most once per run and key; a failure is the run's answer too."""
    kept = _RUN.get()
    if kept is None:
        return make()
    if key not in kept:
        try:
            kept[key] = (make(), None)
        except Exception as exc:
            kept[key] = (None, exc)
    value, failure = kept[key]
    if failure is not None:
        raise failure.with_traceback(None)
    return value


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
    daily_draw: dict[str, Any] = field(default_factory=dict)  # newest one no yearly file has
    daily_draws: tuple[dict[str, Any], ...] = ()  # every one of them, oldest first
    daily_used: bool = False      # it continues the yearly data, so it is calculated with
    daily_included: int = 0       # periods of `rows` that only the daily page has
    yearly_draw: dict[str, Any] = field(default_factory=dict)  # latest_draw without those
    daily_mismatch: tuple[str, ...] = ()  # periods of daily rows the yearly file contradicts
    daily_skipped: str = ""       # why the daily file is not used (data.daily.check_rows)
    daily_halted: str = ""        # why the daily page is not read (data.daily.halted)
    attempt_at: str = ""          # last automatic update (UTC), "" if none was logged ...
    attempt: str = ""             # ... how it ended (data.runs.WORDS) ...
    download_at: str = ""         # ... the last one whose files arrived ...
    success_at: str = ""          # ... and the last one where they also all passed
    run_problems: tuple[str, ...] = ()  # what that attempt could not look up (runs.PROBLEMS)
    overdue: tuple[str, ...] = ()  # draw dates that are due and not stored
    drawn: tuple[str, ...] = ()    # ... and held (draw time passed), due or not yet, not stored
    late: bool = False            # one of them has been due for more than a day
    run_missing: bool = False     # the last daily update left no record here
    next_update: str = ""         # UTC
    unconfirmed: int = 0          # minutes without contact to GitHub, as the browser reports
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
    earlier: tuple[tuple[Draw, ...], ...] = ()  # verified segments before it, if asked for


class _Unusable(Exception):
    """Message is shown to the user."""


def _setting(name: str) -> str:
    return os.environ.get(name, "").strip()


def remote() -> bool:
    """True when the data comes from the bundle the browser brings."""
    return deploy_data.configured() or remote_data.configured()


def configured() -> bool:
    """False when both features are off."""
    return remote() or bool(_setting(ENV_VAR))


def loading() -> bool:
    """True while this session still waits for the browser's bundle, first or again (T-230)."""
    return (remote_data.configured() and not deploy_data.configured()
            and remote_data.current()[2] in (remote_data.WAITING, remote_data.EXPIRED))


def minimum_time() -> str:
    """The fixed minimum time of a remote bundle, else ""."""
    return remote_data.minimum_time()


def label() -> str:
    """What the pages call the data."""
    return "遠端資料" if remote() else "本機資料"


def current(game: str, every_segment: bool = False) -> LocalData | None:
    """None when not configured. Looks at the source again on every call. every_segment also
    fills `earlier` (the research page's re-verification reads the whole history)."""
    if not configured():
        return None
    if remote():
        result, problem = _from_bundle(
            lambda opened, minutes: (_read(opened.members[_member(game)], game,
                                           _daily_member(opened, game)[0], every_segment),
                                     minutes))
        if result is None:
            return LocalData(problem=problem)
        data, minutes = result
        return replace(data, notes=(unconfirmed_text(minutes), *data.notes)) if minutes else data
    if st.get_option("server.address") not in LOOPBACK:  # unset means all interfaces
        return LocalData(problem=NOT_LOOPBACK)
    return load(_setting(ENV_VAR), game, every_segment)


def current_health(game: str) -> Health | None:
    """Same rules as current()."""
    if not configured():
        return None
    if remote():
        result, problem = _from_bundle(lambda opened, minutes: replace(_read_health(
            opened.members[_member(game)],
            lambda: (opened.sources, opened.sources_skipped), game, opened.run,
            *_daily_member(opened, game)),
            packed_at=opened.created_at, packed_by=opened.code_sha, unconfirmed=minutes))
        return Health(problem=problem) if result is None else result
    if st.get_option("server.address") not in LOOPBACK:
        return Health(problem=NOT_LOOPBACK)
    return load_health(_setting(ENV_VAR), game)


def load(root: str, game: str, every_segment: bool = False) -> LocalData:
    """Never raises."""
    path = Path(root).expanduser()
    result, problem = _guarded(
        lambda: _read(_file(path, game), game, _daily(path, game)[0], every_segment))
    return LocalData(problem=problem) if result is None else result


def load_health(root: str, game: str) -> Health:
    """Never raises."""
    def work() -> Health:
        from ..data import provenance, runs

        path = Path(root).expanduser()
        return _read_health(_file(path, game), lambda: provenance.read_facts(path), game,
                            runs.read_run(path), *_daily(path, game))

    result, problem = _guarded(work)
    return Health(problem=problem) if result is None else result


def unconfirmed_text(minutes: int) -> str:
    return (f"同步失敗：瀏覽器回報目前連不上私人資料庫，顯示的是 {minutes:,} 分鐘前確認過的最後有效資料。")


def _from_bundle(read: Callable[[Any, int], Any]) -> tuple[Any, str]:
    """_guarded() on this session's bundle and its unconfirmed minutes."""
    if deploy_data.configured():  # nothing to type: deployment file or read-only fetch (D-101)
        (opened, problem), minutes = deploy_data.current(), 0
    else:
        opened, minutes, problem = remote_data.current()
    if opened is None:
        return None, problem
    return _guarded(lambda: read(opened, minutes))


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


def _daily(root: Path, game: str) -> tuple[Any, str]:
    """(usable rows of the daily result page or None, why not)."""
    from ..data import daily

    return _once(("daily", str(root), game), lambda: daily.read(root, game))


def _daily_member(opened: Any, game: str) -> tuple[Any, str]:
    """The same from a bundle, whose sender may have left the file out."""
    from ..data import daily

    name = f"daily/draws_{game}.csv"
    if not daily.enabled():
        return None, ""
    if name not in opened.members:
        return None, opened.daily_skipped.get(name, "")
    content = opened.members[name]
    return _once(("daily member", content, game), lambda: daily.check_rows(content, game))


def _assess(content: bytes, game: str, daily_rows: Any = None
            ) -> tuple[Any, Any, dict[str, Any], Any]:
    """(observations, resolved, health report) of one game's observation file, continued
    by the daily rows that directly follow, and all daily rows still unconfirmed.
    Within a run the same file and daily rows are parsed once: callers must not change
    what they get."""
    # the daily rows are the run's one object (_once), which the entry keeps alive
    return _once(("assess", game, content, id(daily_rows)),
                 lambda: (_parse(content, game, daily_rows), daily_rows))[0]


def _parse(content: bytes, game: str, daily_rows: Any) -> tuple[Any, Any, dict[str, Any], Any]:
    from ..data import draws, quality

    observations = draws.load_canonical(content)  # verifies every row hash
    if observations.empty:
        raise _Unusable("資料檔沒有任何期別。")
    if set(observations["game"]) != {game}:
        raise _Unusable("壞檔：資料檔含有其他彩種的列。")
    waiting = None
    if daily_rows is not None:
        from ..data import daily

        observations, waiting = daily.extend(observations, daily_rows)
    resolved, report = quality.assess(observations)
    return observations, resolved, report, waiting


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


def _update_facts(stored: Any, waiting: Any, game: str, run: Any) -> dict[str, Any]:
    """What is due and when the next update is, by the Owner's schedule (SPEC 8.5)."""
    from ..data import due

    now = _now()
    days_of = [[date.fromisoformat(day) for day in days] for days in (stored, waiting)]
    result = due.check(game, *days_of, now, run.changes[game])
    drawn = due.check(game, *days_of, now, run.changes[game], delay_hours=0).overdue
    attempt = (datetime.strptime(run.attempt_at, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=timezone.utc) if run.attempt_at else None)
    return {"attempt_at": run.attempt_at, "attempt": run.attempt,
            "download_at": run.download_at, "success_at": run.success_at,
            "run_problems": run.problems,
            "overdue": tuple(d.isoformat() for d in result.overdue), "late": result.late,
            "drawn": tuple(d.isoformat() for d in drawn),
            "run_missing": due.run_missing(result.overdue, attempt, now),
            "next_update": _utc(due.next_due(now, run.changes, (game,)))}


def _latest(observations: Any, clean: Any) -> dict[str, Any]:
    if clean.empty:
        return {}
    row = clean.loc[clean["period"].astype(str).idxmax()]
    stored = observations.loc[observations["period"] == row["period"], "retrieved_at"]
    times = sorted(t for t in stored.astype("string").fillna("") if _UTC_TIME.fullmatch(t))
    return {"latest_draw": _draw(row), "stored_at": times[0] if times else ""}


def _draw(row: Any) -> dict[str, Any]:
    import pandas as pd

    from ..data import draws

    return {"period": str(row["period"]), "date": str(row["draw_date"]),
            "main": [int(row[m]) for m in draws.MAIN],
            "extra": None if pd.isna(row["extra"]) else int(row["extra"])}


def _read_health(content: bytes, facts: Callable[[], tuple[Any, bool]], game: str,
                 run: Any, daily_rows: Any = None, daily_skipped: str = "") -> Health:
    from ..data import quality

    observations, resolved, report, waiting = _assess(content, game, daily_rows)
    wrong = () if daily_rows is None else quality.compare(daily_rows, observations)[1]["period"]
    newest = None if waiting is None or waiting.empty else waiting.iloc[-1]
    yearly = resolved.clean  # the daily rows that continue it are not yet confirmed (SPEC 8.5)
    if waiting is not None:
        yearly = yearly[~yearly["period"].isin(waiting["period"])]
    included = len(resolved.clean) - len(yearly)
    latest = _latest(observations, resolved.clean)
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
        digest=hashlib.sha256(content).hexdigest(), **latest,
        daily_draw={} if newest is None else _draw(newest),
        daily_draws=() if waiting is None else tuple(map(_draw, waiting.to_dict("records"))),
        daily_mismatch=tuple(map(str, wrong)), daily_skipped=daily_skipped,
        daily_used=newest is not None and newest["period"] in set(observations["period"]),
        daily_halted=run.daily_halted,
        daily_included=included,
        # yearly only filters the clean rows: with none filtered out it is the same rows
        yearly_draw=(_latest(observations, yearly) if included else latest).get("latest_draw", {}),
        **_update_facts(resolved.clean["draw_date"],
                        () if waiting is None else waiting["draw_date"], game, run))


def _segment(clean: Any, segment: dict[str, Any], game: str
             ) -> tuple[Any, list[dict[str, Any]], Any]:
    """(rows, history items, parsed request) of one verified segment of the clean rows."""
    import pandas as pd

    from ..data import draws

    rows = clean[clean["period"].between(segment["first_period"], segment["last_period"])]
    if len(rows) != segment["rows"]:
        raise _Unusable("壞檔：區段的期別不一致。")
    history = [{
        "period": str(row.period), "date": str(row.draw_date),
        "main": [int(getattr(row, m)) for m in draws.MAIN],
        "extra": None if pd.isna(row.extra) else int(row.extra),
    } for row in rows.itertuples(index=False)]
    # the request contract is the final check, so the engine cannot reject this history
    return rows, history, parse_request({"game": game, "m": 1, "history": history})


def _read(content: bytes, game: str, daily_rows: Any = None,
          every_segment: bool = False) -> LocalData:
    observations, resolved, report, waiting = _assess(content, game, daily_rows)
    if not report["segments"]:
        raise _Unusable("沒有已驗證的連續區段。")
    segment = report["segments"][-1]
    first, last = segment["first_period"], segment["last_period"]
    rows, history, parsed = _segment(resolved.clean, segment, game)
    earlier = tuple(_segment(resolved.clean, s, game)[2].history
                    for s in report["segments"][:-1]) if every_segment else ()
    newer = (observations["period"] > last) | (observations["draw_date"] > segment["last_date"])
    unconfirmed = 0 if waiting is None else int(waiting["period"].isin(rows["period"]).sum())
    corroborated = tuple(y for y in report.get("corroborated_boundaries", ())
                         if int(first[:-6]) <= y < int(last[:-6]))
    notes = tuple(report["notes"]) + (
        (f"最新 {unconfirmed:,} 期取自發行機構每日結果頁，待年度檔核對。",) if unconfirmed else ())
    return LocalData(
        history=tuple(history), draws=parsed.history, earlier=earlier,
        history_hash=history_hash(parsed.history),
        first_period=first, last_period=last, last_date=segment["last_date"],
        stale="STALE" in report["status"],
        newer_unverified=bool(newer.any()) or (waiting is not None and len(waiting) > unconfirmed),
        notes=notes, corroborated_boundaries=corroborated)

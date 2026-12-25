"""One-shot acceptance of real yearly files on the Owner's own machine (D-044, T-70).

register (SHA-256) -> import -> health -> statistics -> back-test -> one report.

The report is meant to be sent back, so it holds aggregates only: no drawn
numbers, no per-number counts or gaps, no per-draw rows, no local paths, and no
error text that could quote a cell.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pandas as pd

from lotto_studio.backtest import (EngineStrategy, compare, report as backtest_report,
                                   simulate, walk_forward)
from lotto_studio.data import draws, quality
from lotto_studio.data.archive import ArchiveError, read_members
from lotto_studio.data.download import (
    OWNER_SOURCE_ID, is_decision_url, read_recorded, register_owner_supplied)
from lotto_studio.data.fetch import CDN_HOST, MAX_BYTES
from lotto_studio.data.store import now_utc, recorded, write_atomic
from lotto_studio.data.update import import_csv
from lotto_studio.domain.games import GAMES
from lotto_studio.domain.models import Draw
from lotto_studio.stats import main_statistics, uniformity

# Layout confirmed on the real official files (T-70 dispatch).
DATE_FORMAT = "%Y/%m/%d"
_COMMON = {"period": "期別", "draw_date": "開獎日期", **{f"m{i}": f"獎號{i}" for i in range(1, 7)}}
LAYOUT: dict[str, tuple[str, dict[str, str]]] = {
    "L": ("*大樂透_*.csv", _COMMON | {"extra": "特別號"}),
    "P": ("*威力彩_*.csv", _COMMON | {"extra": "第二區"}),
}
URL_BASE = f"https://{CDN_HOST}/app/FilesForDownload/Download/LottoResult/"
# Below this many draws an aggregate can give single draws away: not reported.
MIN_REPORT_PERIODS = 50
TICKETS, SEED = 5, 1


def _safe_reason(exc: BaseException) -> str:
    """Our own messages name rows, columns and members, never cell values."""
    if isinstance(exc, (draws.DataError, ArchiveError)):
        return str(exc)[:300]
    if isinstance(exc, OSError):
        return exc.strerror or "file could not be read"
    return "details withheld; run the import command on this file to see them locally"


def _failure(name: str, stage: str, exc: BaseException, game: str = "") -> dict[str, str]:
    return {"file": name, "game": game, "stage": stage, "error": type(exc).__name__,
            "reason": _safe_reason(exc)}


def _one_file(
    data_dir: Path, path: Path, decision: str, failures: list[dict[str, str]]
) -> dict[str, Any]:
    entry: dict[str, Any] = {"file": path.name, "sha256": None, "imported": {}}
    try:
        if not re.fullmatch(r"20[0-9]{2}\.zip", path.name):
            raise draws.DataError("file name must be the official <year>.zip, e.g. 2025.zip")
        if path.stat().st_size > MAX_BYTES:
            raise draws.DataError(f"file larger than {MAX_BYTES} bytes")
        raw = path.read_bytes()
        url = URL_BASE + path.name
        if not recorded(data_dir, raw, OWNER_SOURCE_ID, f"owner_supplied:{url}"):
            register_owner_supplied(data_dir, raw, url, decision)
        digest = entry["sha256"] = hashlib.sha256(raw).hexdigest()
        raw, source_id = read_recorded(data_dir, digest)
        members = read_members(raw)
    except Exception as exc:  # boundary: one bad file must not stop the others
        failures.append(_failure(path.name, "register", exc))
        return entry
    for game, (pattern, mapping) in LAYOUT.items():
        try:
            names = [n for n in members if fnmatch.fnmatchcase(n, pattern)]
            if len(names) > 1:
                raise draws.DataError(f"{len(names)} members match {pattern}")
            if not names:
                entry["imported"][game] = "no_member"
                continue
            import_csv(data_dir, game, members[names[0]], source_id, f"{digest}!{names[0]}",
                       mapping, DATE_FORMAT, None)
            entry["imported"][game] = "ok"
        except Exception as exc:
            entry["imported"][game] = "failed"
            failures.append(_failure(path.name, "import", exc, game))
    return entry


def _health(health: dict[str, Any]) -> dict[str, Any]:
    keep = ("status", "rows", "verified_rows", "single_source_rows", "owner_supplied_rows",
            "rights_fully_verified", "notes", "earliest", "latest", "unverified_boundaries",
            "calendar_version", "segments", "missing_extra")
    out = {key: health[key] for key in keep}
    for key, source in (("missing_periods", "missing"), ("quarantined", "quarantined_periods"),
                        ("integrity_errors", "integrity_errors")):
        out[key] = None if health[source] is None else len(health[source])
    return out


def _statistics(history: list[Draw], game: str) -> dict[str, Any]:
    if len(history) < MIN_REPORT_PERIODS:
        return {"skipped": f"fewer than {MIN_REPORT_PERIODS} draws in the segment"}
    main = main_statistics(history, game)
    if main.error:
        return {"error": main.error.value}
    out = {key: getattr(main, key) for key in (
        "periods", "first_date", "last_date", "sum_mean", "odd_counts", "longest_runs",
        "zones_used", "zone_peaks")}
    out["uniformity"] = asdict(main.uniformity)
    # Special / second number, tested on its own (one value per draw).
    values = [d.extra for d in history if d.extra is not None]
    pool = GAMES[game].extra_n
    if len(values) >= MIN_REPORT_PERIODS:
        counts = [values.count(x) for x in range(1, pool + 1)]
        out["extra_uniformity"] = asdict(uniformity(counts, len(values), k=1))
        out["extra_samples"] = len(values)
    return out


def _backtest(history: list[Draw], game: str, periods: int) -> dict[str, Any]:
    judged = min(periods, len(history) - 1)
    # Hit counts over a handful of periods would give away what single draws were.
    if judged < MIN_REPORT_PERIODS:
        return {"skipped": f"fewer than {MIN_REPORT_PERIODS} judged periods"}
    settings = {"game": game, "m": TICKETS, "seed": SEED}
    strategy = EngineStrategy(settings)
    result = walk_forward(game, history, strategy, warmup=len(history) - judged)
    simulation = simulate(result, seed=SEED)
    out = backtest_report(result, simulation, compare(result, simulation), settings)
    for key in ("time_limited_period_ids", "refine_limited_period_ids"):
        out.pop(key, None)
    out["statuses"] = dict(strategy.statuses)
    return out


def _game(data_dir: Path, game: str, periods: int) -> dict[str, Any]:
    path = data_dir / "observations" / f"draws_{game}.csv"
    if not path.is_file():
        return {"skipped": "no data imported"}
    observations = draws.load_canonical(path.read_bytes())
    resolved, health = quality.assess(observations)
    out: dict[str, Any] = {"health": _health(health)}
    if not health["segments"]:
        out["statistics"] = out["backtest"] = {"skipped": "no verified segment"}
        return out
    # One gap-free run only: the longest verified segment.
    segment = max(health["segments"], key=lambda s: s["rows"])
    rows = resolved.clean[resolved.clean["period"].between(
        segment["first_period"], segment["last_period"])]
    history = [Draw(str(r.period), str(r.draw_date),
                    tuple(int(getattr(r, m)) for m in draws.MAIN),
                    None if pd.isna(r.extra) else int(r.extra))
               for r in rows.itertuples(index=False)]
    out["segment_used"] = segment
    for name, step in (("statistics", lambda: _statistics(history, game)),
                       ("backtest", lambda: _backtest(history, game, periods))):
        try:
            out[name] = step()
        except Exception as exc:
            out[name] = {"error": type(exc).__name__}
    return out


def run(data_dir: Path, zips: Path, decision: str, backtest_periods: int = 100) -> dict[str, Any]:
    """Safe to repeat: registered files and imported rows are not added twice."""
    if not is_decision_url(decision):
        raise ValueError("--decision must be an Issue comment URL of this repository "
                         "(copy the whole command from deploy/acceptance.md)")
    if not zips.is_dir():
        raise ValueError("--zips must be a folder holding the yearly ZIP files")
    files = sorted(p for p in zips.iterdir() if p.is_file() and p.suffix.lower() == ".zip")
    if not files:
        raise ValueError("no .zip file in the --zips folder")
    failures: list[dict[str, str]] = []
    entries = [_one_file(data_dir, path, decision, failures) for path in files]
    years = sorted(int(e["file"][:4]) for e in entries if e["sha256"])
    games: dict[str, Any] = {}
    for game in LAYOUT:
        try:
            games[game] = _game(data_dir, game, backtest_periods)
        except Exception as exc:
            games[game] = {"error": type(exc).__name__}
            failures.append(_failure(f"draws_{game}", "analyse", exc, game))
    return {
        "report_version": 1, "generated_at": now_utc(), "contains_draw_numbers": False,
        "rights": quality.RIGHTS_NOTE, "files": entries,
        "years": {"received": years,
                  "missing_between": sorted(set(range(years[0], years[-1] + 1)) - set(years))
                  if years else []},
        "games": games, "failures": failures,
    }


def write_report(data_dir: Path, report: dict[str, Any], target: Path | None = None) -> Path:
    path = target or data_dir / "reports" / (
        "acceptance-" + report["generated_at"].replace(":", "").replace("-", "") + ".json")
    write_atomic(path, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return path

"""One-shot acceptance of real yearly files on the Owner's own machine (D-044, T-70).

register (SHA-256) -> import -> health -> statistics -> back-test -> one report.
``recheck`` repeats the analysis on the stored observations, without any import (D-052).

The report is meant to be sent back, so it holds aggregates only: no drawn
numbers, no per-number counts or gaps, no per-draw rows, no local paths, and no
error text that could quote a cell.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import platform
import re
import sys
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pandas as pd

import acceptance_checks as checks
from lotto_studio.backtest import (compare, report as backtest_report, simulate,
                                   simulation_runs, walk_forward)
from lotto_studio.data import draws, quality
from lotto_studio.data.archive import ArchiveError, read_members
from lotto_studio.data.download import (
    OWNER_SOURCE_ID, SOURCE_ID, is_decision_url, read_recorded, register_owner_supplied)
from lotto_studio.data.fetch import CDN_HOST, MAX_BYTES
from lotto_studio.data.layout import DATE_FORMAT, LAYOUT
from lotto_studio.data.schedule import CALENDARS
from lotto_studio.data.store import now_utc, recorded, write_atomic
from lotto_studio.data.update import import_csv
from lotto_studio.domain.games import GAMES
from lotto_studio.engine.api import RNG_VERSION
from lotto_studio.domain.models import Draw
from lotto_studio.stats import main_statistics, uniformity

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "deploy" / "nas"))
from nas_run import code_digest  # noqa: E402  (same digest as the NAS version pin)

URL_BASE = f"https://{CDN_HOST}/app/FilesForDownload/Download/LottoResult/"
# Below this many draws an aggregate can give single draws away: not reported.
MIN_REPORT_PERIODS = 50
TICKETS, SEED = 5, 1
ID_LIMIT = 500  # longest list of period identifiers put in a report
# The only strings from the data that may be listed. A damaged period cell can hold
# anything, numbers included, so whatever else there is gets counted, never copied.
PERIOD_ID = re.compile(r"[0-9]{9}")
GAP_ID = re.compile(r"[0-9]{9}|[0-9]{2,3}: whole year")
ZIP_NAME = re.compile(r"20[0-9]{2}\.zip")
SHA256 = re.compile(r"[0-9a-f]{64}")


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
        if not ZIP_NAME.fullmatch(path.name):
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


def _calendar_evidence(clean: pd.DataFrame, game: str) -> dict[str, Any]:
    """Per year, when draws fell (T-37): weekday counts and the last draw, no numbers."""
    rows = clean[clean["period"].astype(str).str.fullmatch(r"[0-9]{9}")]
    out: dict[str, Any] = {}
    for year, part in rows.groupby(rows["period"].astype(str).str[:3]):
        last = part.sort_values("period").iloc[-1]
        end = CALENDARS[game].year_end(int(year) + 1911)
        weekdays = pd.to_datetime(part["draw_date"]).dt.day_name().value_counts()
        out[str(year)] = {
            "weekdays": {str(day): int(n) for day, n in sorted(weekdays.items())},
            "last_sequence": int(str(last["period"])[3:]), "last_date": str(last["draw_date"]),
            # (draws, last date) by the registered calendar; null = year not verified
            "calendar_year_end": None if end is None else [end[0], end[1].isoformat()],
        }
    return out


def _health(health: dict[str, Any], periods: pd.Series) -> dict[str, Any]:
    keep = ("status", "rows", "verified_rows", "single_source_rows", "owner_supplied_rows",
            "rights_fully_verified", "notes", "earliest", "latest", "unverified_boundaries",
            "calendar_version", "segments", "missing_extra")
    out = {key: health[key] for key in keep}
    out["corroborated_boundaries"] = health.get("corroborated_boundaries")  # D-052; else null
    for key, source in (("missing_periods", "missing"), ("quarantined", "quarantined_periods"),
                        ("integrity_errors", "integrity_errors")):
        out[key] = None if health[source] is None else len(health[source])
    # SPEC 8.3 asks for gaps one by one. These are period identifiers, never numbers.
    for key, source, shape in (("missing_period_ids", "missing", GAP_ID),
                               ("quarantined_period_ids", "quarantined_periods", PERIOD_ID),
                               ("integrity_error_ids", "integrity_errors", PERIOD_ID)):
        out[key] = None if health[source] is None else [
            x for x in map(str, health[source]) if shape.fullmatch(x)][:ID_LIMIT]
    known = [p for p in periods.astype(str) if PERIOD_ID.fullmatch(p)]
    out["rows_by_year"] = dict(sorted(Counter(p[:3] for p in known).items()))
    out["unrecognised_period_rows"] = len(periods) - len(known)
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
    out["cross_check"] = checks.cross_check_main(history, game, main)
    out["special"] = checks.special_statistics(history, game)
    # Special / second number, tested on its own (one value per draw).
    values = [d.extra for d in history if d.extra is not None]
    pool = GAMES[game].extra_n
    if len(values) >= MIN_REPORT_PERIODS:
        counts = [values.count(x) for x in range(1, pool + 1)]
        out["extra_uniformity"] = asdict(uniformity(counts, len(values), k=1))
        out["extra_samples"] = len(values)
    return out


def _backtest(history: tuple[Draw, ...], game: str, periods: int,
              walked: list[dict[str, Any]]) -> dict[str, Any]:
    judged = min(periods, len(history) - 1)
    # Hit counts over a handful of periods would give away what single draws were.
    if judged < MIN_REPORT_PERIODS:
        return {"skipped": f"fewer than {MIN_REPORT_PERIODS} judged periods"}
    settings = {"game": game, "m": TICKETS, "seed": SEED}
    strategy = checks.RecordingStrategy(settings)
    warmup = len(history) - judged
    result = walk_forward(game, history, strategy, warmup=warmup)
    walked.extend(strategy.runs)
    tests = (1 + any(p.extra_hits is not None for p in result.periods)
             + len(result.tier_counts()))  # as many as compare() tests
    simulation = simulate(result, runs=simulation_runs(tests), seed=SEED)
    out = backtest_report(result, simulation, compare(result, simulation), settings)
    for key in ("time_limited_period_ids", "refine_limited_period_ids"):
        out.pop(key, None)
    out["statuses"] = dict(strategy.statuses)
    out["leakage_and_repeat"] = checks.leakage_and_repeat(history, game, result, settings)
    out["random_control"] = checks.random_control(history, game, TICKETS, SEED, warmup)
    return out


def _feasibility(history: tuple[Draw, ...], game: str,
                 walked: list[dict[str, Any]]) -> dict[str, Any]:
    if len(history) < MIN_REPORT_PERIODS:
        return {"skipped": f"fewer than {MIN_REPORT_PERIODS} draws in the segment"}
    return checks.feasibility(history, game, TICKETS, SEED, walked)


def _failed_checks(block: dict[str, Any]) -> list[str]:
    """Names of the checks that did not pass."""
    bad = [f"statistics.{k}" for k, ok in block.get("cross_check", {}).items() if not ok]
    bad += [f"special.{label}.{k}" for label, part in block.get("special", {}).items()
            for k, ok in part.get("cross_check", {}).items() if not ok]
    if not block.get("leakage_and_repeat", {}).get("passed", True):
        bad.append("backtest.leakage_and_repeat")   # differs, or nothing was comparable
    if not block.get("random_control", {}).get("within", True):
        bad.append("backtest.random_control")
    return bad


def _progress(text: str) -> None:
    print(f"... {text}", file=sys.stderr, flush=True)


def _history(clean: pd.DataFrame, segment: dict[str, Any]) -> tuple[Draw, ...]:
    """The draws of one gap-free run, oldest first."""
    rows = clean[clean["period"].between(segment["first_period"], segment["last_period"])]
    return tuple(Draw(str(r.period), str(r.draw_date),
                      tuple(int(getattr(r, m)) for m in draws.MAIN),
                      None if pd.isna(r.extra) else int(r.extra))
                 for r in rows.itertuples(index=False))


def _steps(history: tuple[Draw, ...], game: str, periods: int,
           suffix: str) -> list[tuple[str, Callable[[], dict[str, Any]]]]:
    """Statistics, back-test and feasibility of one run, keyed with ``suffix``."""
    walked: list[dict[str, Any]] = []  # the back-test's engine runs, reused by feasibility
    return [("statistics" + suffix, lambda: _statistics(history, game)),
            ("backtest" + suffix, lambda: _backtest(history, game, periods, walked)),
            ("feasibility" + suffix, lambda: _feasibility(history, game, walked))]


def _game(data_dir: Path, game: str, periods: int,
          failures: list[dict[str, str]]) -> dict[str, Any]:
    path = data_dir / "observations" / f"draws_{game}.csv"
    if not path.is_file():
        return {"skipped": "no data imported"}
    observations = draws.load_canonical(path.read_bytes())
    resolved, health = quality.assess(observations)
    out: dict[str, Any] = {"health": _health(health, resolved.clean["period"]),
                           "calendar_evidence": _calendar_evidence(resolved.clean, game)}
    if out["health"]["unrecognised_period_rows"]:   # counted only: the cell is never copied
        failures.append({"file": f"draws_{game}", "game": game, "stage": "check",
                         "error": "Mismatch", "reason": "health.unrecognised_period_rows"})
    if not health["segments"]:
        out["statistics"] = out["backtest"] = out["feasibility"] = {
            "skipped": "no verified segment"}
        return out
    # Statistics and the back-test use one gap-free run only: the longest verified segment.
    segment = max(health["segments"], key=lambda s: s["rows"])
    history = _history(resolved.clean, segment)
    out["segment_used"] = segment
    steps = _steps(history, game, periods, "")
    # The app works on the newest run (ui/local_data.py), which may not be the longest.
    newest = health["segments"][-1]
    if newest != segment:
        out["latest_segment_used"] = newest
        steps += _steps(_history(resolved.clean, newest), game, periods, "_latest_segment")
    for name, step in steps:
        _progress(f"{game} {name}")
        try:
            out[name] = step()
        except Exception as exc:
            out[name] = {"error": type(exc).__name__}
            failures.append(_failure(f"draws_{game}", name, exc, game))
            continue
        for check in _failed_checks(out[name]):
            # A mismatch on the newest run says so: the longest run may still agree.
            stage = "check" + ("_latest_segment" if name.endswith("_latest_segment") else "")
            failures.append({"file": f"draws_{game}", "game": game, "stage": stage,
                             "error": "Mismatch", "reason": check})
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
    started = time.monotonic()
    _progress(f"importing {len(files)} file(s)")
    failures: list[dict[str, str]] = []
    entries = [_one_file(data_dir, path, decision, failures) for path in files]
    games = _games(data_dir, tuple(LAYOUT), backtest_periods, failures)
    return _report(entries, games, failures, started)


def recorded_zips(data_dir: Path) -> list[dict[str, str]]:
    """The yearly ZIPs the manifest records: what ties a recheck to the first report."""
    found = set()
    for line in (data_dir / "manifest.jsonl").read_text("utf-8").splitlines():
        entry = json.loads(line) if line else {}
        name = str(entry.get("origin", "")).rsplit("/", 1)[-1]
        digest = str(entry.get("sha256", ""))
        if (entry.get("source_id") in (SOURCE_ID, OWNER_SOURCE_ID)
                and ZIP_NAME.fullmatch(name) and SHA256.fullmatch(digest)):
            found.add((name, digest))
    return [{"file": name, "sha256": digest} for name, digest in sorted(found)]


def recheck(data_dir: Path, games: tuple[str, ...] = ("P",),
            backtest_periods: int = 100) -> dict[str, Any]:
    """Measure the stored observations again. Reads only: no ZIP, no import (D-052)."""
    if not (data_dir / "manifest.jsonl").is_file() or not any(
            (data_dir / "observations" / f"draws_{game}.csv").is_file() for game in games):
        raise ValueError("no imported data for these games: --data-dir must be the folder "
                         "used for accept")
    started = time.monotonic()
    entries = recorded_zips(data_dir)
    failures: list[dict[str, str]] = []
    measured = _games(data_dir, games, backtest_periods, failures)
    return _report(entries, measured, failures, started) | {
        "mode": "recheck",
        "parameters": {"games": list(games), "backtest_periods": backtest_periods,
                       "tickets": TICKETS, "seed": SEED},
    }


def _games(data_dir: Path, names: tuple[str, ...], periods: int,
           failures: list[dict[str, str]]) -> dict[str, Any]:
    games: dict[str, Any] = {}
    for game in names:
        try:
            games[game] = _game(data_dir, game, periods, failures)
        except Exception as exc:
            games[game] = {"error": type(exc).__name__}
            failures.append(_failure(f"draws_{game}", "analyse", exc, game))
    return games


def _report(entries: list[dict[str, Any]], games: dict[str, Any],
            failures: list[dict[str, str]], started: float) -> dict[str, Any]:
    years = sorted({int(e["file"][:4]) for e in entries if e["sha256"]})
    return {
        "report_version": 2, "generated_at": now_utc(), "contains_draw_numbers": False,
        "tool": {"code_digest": code_digest(ROOT), "rng_version": RNG_VERSION,
                 "python": platform.python_version(), "cpus": os.cpu_count()},
        "elapsed_seconds": round(time.monotonic() - started),
        "rights": quality.RIGHTS_NOTE, "files": entries,
        "years": {"received": years,
                  "missing_between": sorted(set(range(years[0], years[-1] + 1)) - set(years))
                  if years else []},
        "games": games, "failures": failures,
    }


def write_report(data_dir: Path, report: dict[str, Any], target: Path | None = None) -> Path:
    stamp = report["generated_at"].replace(":", "").replace("-", "")
    kind = report.get("mode", "acceptance")
    path = target or data_dir / "reports" / f"{kind}-{stamp}.json"
    write_atomic(path, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return path

"""The checks of scripts/real_data_check.py. Inputs are the real data only (D-089).

No draw row or draw field is ever changed, not even in a copy: that would be a made-up
draw (D-089, auditor's line on Issue #1). Cases are made by truncating the real history, by
legal parameters of the product code, and by changing bytes of records (sum list, snapshot
note, manifest) in a copy. Expected values are computed here, from the SPEC, without the
product's verifier, predicates, statistics or grading.

Every check returns (cases run, failures by fixed code, further counts). Nothing else
leaves: no period, date, number or file content.
"""
from __future__ import annotations

import csv
import fnmatch
import hashlib
import io
import json
import math
import shutil
import time
import zipfile
from collections import Counter
from datetime import datetime
from functools import lru_cache
from itertools import chain, combinations
from math import comb
from pathlib import Path
from typing import Any, Callable

import numpy as np

from lotto_studio.backtest import (EngineStrategy, compare, exact_baseline, random_strategy,
                                   walk_forward)
from lotto_studio.data import archive, draws, quality, snapshot
from lotto_studio.data.download import OWNER_SOURCE_ID, SOURCE_ID, read_recorded
from lotto_studio.data.layout import DATE_FORMAT, LAYOUT
from lotto_studio.data.update import import_csv
from lotto_studio.domain import prizes
from lotto_studio.domain.models import Draw, parse_request
from lotto_studio.engine.api import count_passes, generate
from lotto_studio.engine.verify import verify_tickets
from lotto_studio.stats import extra_statistics, main_statistics
from lotto_studio.ui import prize as ui_prize

Result = tuple[int, dict[str, int], dict[str, int]]
POOL = {"L": 49, "P": 38}
EXTRA_POOL = {"L": 49, "P": 8}
MAINS = tuple(f"m{i}" for i in range(1, 7))
HASHED = ("game", "period", "draw_date", *MAINS, "extra")
YEARLY = (SOURCE_ID, OWNER_SOURCE_ID)
FILES = ("observations", "canonical", "quarantine", "raw")
CHUNK = 1 << 20
TICKETS = 5


class Skip(Exception):
    """Nothing to check; the message is one of the runner's fixed reasons."""


class Budget:
    """A slow computer leaves cases out and says so, instead of losing what ran."""

    until = math.inf
    left_out = 0

    @classmethod
    def spent(cls) -> bool:
        over = time.monotonic() > cls.until
        cls.left_out += over
        return over


# ---- reading ----------------------------------------------------------------------------

def table(data: Path, folder: str, game: str) -> list[dict[str, str]]:
    path = data / folder / f"draws_{game}.csv"
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def observed(data: Path, game: str) -> list[dict[str, str]]:
    rows = table(data, "observations", game)
    if not rows:
        raise Skip("no_data")
    return rows


def key(row: dict[str, str]) -> tuple[Any, ...]:
    return (row["period"], row["draw_date"], tuple(int(row[m]) for m in MAINS),
            int(row["extra"]) if row["extra"] else None)


def whole(rows: list[dict[str, str]]) -> Counter[tuple[str, ...]]:
    return Counter(tuple(row.values()) for row in rows)


def assessed(data: Path, game: str):  # type: ignore[no-untyped-def]
    observed(data, game)
    path = data / "observations" / f"draws_{game}.csv"
    return quality.assess(draws.load_canonical(path.read_bytes()))


def segments(data: Path, game: str) -> list[tuple[Draw, ...]]:
    """The gap-free runs the product itself would use (checked separately by D4)."""
    resolved, health = assessed(data, game)
    clean = resolved.clean
    out = []
    for run in health["segments"]:
        part = clean[clean["period"].between(run["first_period"], run["last_period"])]
        out.append(tuple(Draw(str(r.period), str(r.draw_date),
                              tuple(int(getattr(r, m)) for m in MAINS),
                              None if str(r.extra) == "<NA>" else int(r.extra))
                         for r in part.itertuples(index=False)))
    if not out:
        raise Skip("insufficient_history")
    return out


def latest(data: Path, game: str, need: int = 1) -> tuple[Draw, ...]:
    """The newest run: what the app calculates with."""
    history = segments(data, game)[-1]
    if len(history) < need:
        raise Skip("insufficient_history")
    return history


def items(history: tuple[Draw, ...]) -> list[dict[str, Any]]:
    return [{"period": d.period, "date": d.date, "main": list(d.main), "extra": d.extra}
            for d in history]


def spread(low: int, high: int, count: int) -> list[int]:
    """Up to ``count`` indices from low to high, ends included."""
    return sorted({int(x) for x in np.linspace(low, high, count)}) if high >= low else []


def copy_data(data: Path, target: Path, names: tuple[str, ...] = FILES) -> Path:
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    for name in names:
        if (data / name).is_dir():
            shutil.copytree(data / name, target / name)
    for path in data.glob("*.jsonl"):
        shutil.copyfile(path, target / path.name)
    return target


def manifest(data: Path) -> list[dict[str, Any]]:
    path = data / "manifest.jsonl"
    lines = path.read_text("utf-8").splitlines() if path.is_file() else []
    return [json.loads(line) for line in lines if line]


def archives(data: Path) -> list[tuple[str, str]]:
    """(sha256, source id) of the recorded yearly ZIPs, oldest record first."""
    found: dict[str, str] = {}
    for entry in manifest(data):
        path = data / "raw" / f"{entry['sha256']}.bin"
        if (entry["source_id"] in YEARLY and "!" not in entry["origin"] and path.is_file()
                and zipfile.is_zipfile(path)):
            found.setdefault(entry["sha256"], entry["source_id"])
    if not found:
        raise Skip("no_archive")
    return list(found.items())


def member(data: Path, digest: str, game: str) -> tuple[str, bytes] | None:
    members = archive.read_members(read_recorded(data, digest)[0])
    names = [n for n in members if fnmatch.fnmatchcase(n, LAYOUT[game][0])]
    return (names[0], members[names[0]]) if len(names) == 1 else None


def load(data: Path, game: str, content: bytes, source: str, origin: str) -> None:
    """The product's own import, into a throwaway copy only."""
    import_csv(data, game, content, source, origin, LAYOUT[game][1], DATE_FORMAT, None)


def accepted(data: Path, game: str, content: bytes, source: str) -> bool:
    try:
        draws.normalise(draws.read_csv(content), game, LAYOUT[game][1], DATE_FORMAT, source, "")
    except draws.DataError:
        return False
    return True


# ---- D: data completeness, history, tampering -------------------------------------------

def check_d1(data: Path, game: str, work: Path) -> Result:
    raw = sorted((data / "raw").glob("*.bin"))
    entries, broken = [], 0
    path = data / "manifest.jsonl"
    for line in path.read_text("utf-8").splitlines() if path.is_file() else []:
        try:
            entry = json.loads(line)
            entries.append((entry["sha256"], entry["bytes"]))
        except (ValueError, KeyError, TypeError):
            broken += bool(line)
    if not raw:
        if entries:
            return len(entries), {"raw_missing": len(entries)}, {}
        raise Skip("no_raw")
    sizes = {p.stem: p.stat().st_size for p in raw}
    bad = {
        "hash_mismatch": sum(hashlib.sha256(p.read_bytes()).hexdigest() != p.stem for p in raw),
        "manifest_unreadable": broken,
        "raw_missing": sum(digest not in sizes for digest, _ in entries),
        "size_mismatch": sum(sizes.get(digest, size) != size for digest, size in entries),
    }
    return len(raw) + len(entries), bad, {"raw_files": len(raw), "manifest_lines": len(entries)}


def check_d2(data: Path, game: str, work: Path) -> Result:
    observed(data, game)
    rows, wrong, refused = 0, 0, 0
    for folder in ("observations", "canonical", "quarantine"):
        for row in table(data, folder, game):
            text = ",".join(row[f] for f in HASHED) + "\n"
            wrong += hashlib.sha256(text.encode()).hexdigest() != row["content_sha256"]
            rows += 1
        path = data / folder / f"draws_{game}.csv"
        if path.is_file():
            try:
                draws.load_canonical(path.read_bytes())
            except draws.DataError:
                refused += 1
    return rows, {"row_hash_mismatch": wrong, "file_refused": refused}, {}


def check_d3(data: Path, game: str, work: Path) -> Result:
    rows = observed(data, game)
    contents: dict[str, set[str]] = {}
    for row in rows:
        contents.setdefault(row["period"], set()).add(row["content_sha256"])
    conflicting = {p for p, found in contents.items() if len(found) > 1}
    canonical = table(data, "canonical", game)
    held = Counter(row["period"] for row in canonical)
    expected = {p: next(iter(found)) for p, found in contents.items() if p not in conflicting}
    wrong = sum(expected.get(row["period"]) != row["content_sha256"] for row in canonical)
    wrong += len(set(expected) - set(held))
    quarantine = whole(table(data, "quarantine", game))
    should = whole([row for row in rows if row["period"] in conflicting])
    resolved, _ = assessed(data, game)
    product = set(map(str, resolved.quarantine["period"]))
    bad = {
        "canonical_mismatch": wrong,
        "duplicate_period": sum(n > 1 for n in held.values()),
        "quarantine_mismatch": sum((quarantine - should).values()) + sum(
            (should - quarantine).values()),
        "product_disagrees": len(product ^ conflicting),
    }
    return len(contents), bad, {"conflicting_periods": len(conflicting)}


def check_d4(data: Path, game: str, work: Path) -> Result:
    import pandas as pd

    resolved, health = assessed(data, game)
    rows = [(str(r.period), str(r.draw_date)) for r in resolved.clean.itertuples(index=False)]
    shaped = sorted((p, d) for p, d in rows if len(p) == 9 and p.isascii() and p.isdigit())
    years: dict[int, set[int]] = {}
    for period, _ in shaped:
        years.setdefault(int(period[:3]), set()).add(int(period[3:]))
    gaps: set[str] = set()
    for year in range(min(years), max(years) + 1) if years else ():
        have = years.get(year)
        if have is None:
            gaps.add(f"{year}: whole year")
            continue
        start = min(have) if year == min(years) else 1
        gaps |= {str(year * 1_000_000 + s) for s in range(start, max(have)) if s not in have}
    product = draws.missing_periods(pd.Series([p for p, _ in shaped], dtype="string"))
    seen = Counter(d for _, d in shaped)
    order = {p for i, (p, d) in enumerate(shaped)
             if seen[d] > 1 or (i and d <= shaped[i - 1][1])}
    broken_runs, covered = 0, 0
    for run in health["segments"]:
        part = [(p, d) for p, d in shaped if run["first_period"] <= p <= run["last_period"]]
        covered += len(part)
        follows = all(
            int(b[0]) == int(a[0]) + 1 or (int(b[0][:3]) == int(a[0][:3]) + 1
                                           and int(b[0][3:]) == 1)
            for a, b in zip(part, part[1:]))
        broken_runs += not (part and follows and len(part) == run["rows"]
                            and part[0][1] == run["first_date"]
                            and part[-1][1] == run["last_date"])
    bad = {
        "bad_period_form": len(rows) - len(shaped),
        "gap_disagreement": len(gaps ^ set(product or ())),
        "order_disagreement": len(order ^ set(quality.integrity_errors(resolved.clean))),
        "date_order_errors": len(order),
        "year_mismatch": sum(int(d[:4]) - 1911 != int(p[:3]) for p, d in shaped),
        "broken_segment": broken_runs,
        "verified_count_wrong": int(covered != health["verified_rows"]),
    }
    return len(rows), bad, {"gaps": len(gaps), "segments": len(health["segments"]),
                            "verified_rows": covered}


def official_rows(content: bytes, game: str) -> set[tuple[Any, ...]]:
    """A second reading of an official yearly file, without the product's parser."""
    reader = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""))
    header = next(reader)
    at = {name: header.index(name) for name in (
        "期別", "開獎日期", *(f"獎號{i}" for i in range(1, 7)),
        "特別號" if game == "L" else "第二區")}
    out = set()
    for row in reader:
        if not any(cell.strip() for cell in row):
            continue
        cell = {name: row[i].strip() if i < len(row) else "" for name, i in at.items()}
        period = cell.pop("期別")
        day = datetime.strptime(cell.pop("開獎日期"), "%Y/%m/%d").date()
        if len(period) == 8 and period.startswith(str(day.year - 1911)) and day.year < 2011:
            period = "0" + period
        numbers = tuple(sorted(int(cell.pop(f"獎號{i}")) for i in range(1, 7)))
        (extra,) = cell.values()
        out.add((period, day.isoformat(), numbers, int(extra) if extra else None))
    return out


def check_d5(data: Path, game: str, work: Path) -> Result:
    rows = observed(data, game)
    stored = {key(row) for row in rows}
    pattern = "*大樂透_*.csv" if game == "L" else "*威力彩_*.csv"
    found: set[tuple[Any, ...]] = set()
    parsed, missing, differs, rejected, used, unbound = 0, 0, 0, 0, 0, 0
    for digest, source in archives(data):
        path = data / "raw" / f"{digest}.bin"
        with zipfile.ZipFile(path, metadata_encoding="cp950") as handle:
            names = [n for n in handle.namelist() if fnmatch.fnmatchcase(n, pattern)]
            content = handle.read(names[0]) if len(names) == 1 else None
        try:
            theirs = member(data, digest, game)
        except ValueError:  # no usable record, or the product refuses the archive
            unbound += 1
            continue
        if content is None:
            differs += theirs is not None
            continue
        differs += theirs is None or theirs[1] != content
        if not accepted(data, game, content, source):
            rejected += 1
            continue
        used += 1
        mine = official_rows(content, game)
        parsed += len(mine)
        missing += len(mine - stored)
        found |= mine
    orphans = sum(key(row) not in found for row in rows if row["source_id"] in YEARLY)
    bad = {"row_not_stored": missing, "member_disagreement": differs, "archive_refused": unbound,
           "stored_row_not_in_files": 0 if rejected or unbound else orphans}
    return parsed, bad, {"files_read": used, "files_rejected": rejected}


def check_d6(data: Path, game: str, work: Path) -> Result:
    observed(data, game)
    files = archives(data)
    copy = copy_data(data, work / "d6")
    before = {f: whole(table(copy, f, game)) for f in FILES[:3]}
    raw = {p.name for p in (copy / "raw").iterdir()}
    lines = len(manifest(copy))
    imports, rejected = 0, 0
    for digest, source in [*files, *reversed(files)]:  # again, then oldest last
        try:
            found = member(copy, digest, game)
        except ValueError:
            rejected += 1
            continue
        if not found:
            continue
        try:
            load(copy, game, found[1], source, f"{digest}!{found[0]}")
            imports += 1
        except draws.DataError:
            rejected += 1
    after = {f: whole(table(copy, f, game)) for f in FILES[:3]}
    bad = {
        "rows_lost": sum((before["observations"] - after["observations"]).values()),
        "rows_added": sum((after["observations"] - before["observations"]).values()),
        "canonical_changed": int(before["canonical"] != after["canonical"]),
        "quarantine_changed": int(before["quarantine"] != after["quarantine"]),
        "raw_removed": len(raw - {p.name for p in (copy / "raw").iterdir()}),
    }
    return imports, bad, {"files_rejected": rejected,
                          "manifest_lines_added": len(manifest(copy)) - lines}


def check_k1(data: Path, game: str, work: Path) -> Result:
    if not any((data / "raw").glob("*.bin")):
        raise Skip("no_raw")
    copy = copy_data(data, work / "k1", (*FILES, "daily"))
    head = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:40]  # a real reference
    made = snapshot.create(copy, head)
    release, sums = Path(made["path"]), made["sums_sha256"]
    refused = int(bool(snapshot.verify(release, sums)))
    restored = work / "restored"
    refused += bool(snapshot.restore(release, restored, sums))
    wrong = sums[:-1] + ("0" if sums[-1] != "0" else "1")
    missed = int(not snapshot.verify(restored, wrong))
    # records only: a changed byte in a draw file would be a made-up draw
    records = (snapshot.SUMS_NAME, snapshot.META_NAME, "manifest.jsonl")
    targets = [restored / name for name in records if (restored / name).is_file()]
    for path in targets:
        content = path.read_bytes()
        middle = len(content) // 2
        path.write_bytes(content[:middle] + bytes([content[middle] ^ 1]) + content[middle + 1:])
        missed += not snapshot.verify(restored, sums)
        path.write_bytes(content)
    return len(targets) + 3, {"intact_refused": refused, "change_missed": missed}, {}


# ---- E1: the 14 conditions, written from SPEC 1.2 ----------------------------------------

class Past:
    """What the history-dependent conditions read, computed the plain way."""

    def __init__(self, history: tuple[Draw, ...], n: int) -> None:
        self.history, self.n, self.size = history, n, len(history)
        last = {x: i for i, d in enumerate(history) for x in d.main}
        self.gap = [self.size - 1 - last[x] if x in last else self.size for x in range(n + 1)]
        self.previous = set(history[-1].main) if history else set()

    def lacking(self, cid: str, p: Any) -> bool:
        need = {"S01": 1, "S14": 1, "S06": p.get("W") or 20,
                "S07": max(50, p.get("theta", 0)), "S13": p.get("W", 0)}.get(cid, 0)
        return self.size < need

    def flags(self, numbers: Any) -> np.ndarray:
        out = np.zeros(self.n + 1, dtype=np.int8)
        out[sorted(numbers)] = 1
        return out

    def hot_cold(self, p: Any) -> tuple[np.ndarray, np.ndarray]:
        window = self.history[-p["W"]:] if p["W"] else self.history
        seen = Counter(x for d in window for x in d.main)
        order = sorted(range(1, self.n + 1), key=lambda x: (-seen[x], self.gap[x], x))
        return self.flags(order[:p["hot_n"]]), self.flags(order[-p["cold_n"]:])

    def frequent_pairs(self, p: Any) -> np.ndarray:
        together = Counter(pair for d in self.history[-p["W"]:]
                           for pair in combinations(sorted(d.main), 2))
        out = np.zeros((self.n + 1, self.n + 1), dtype=bool)
        for (i, j), count in together.items():
            out[i, j] = count > p["cmax"]
        return out


def holds(cid: str, p: Any, rows: np.ndarray, past: Past) -> np.ndarray:
    """Which rows (ascending numbers) pass condition ``cid``."""
    def within(value: np.ndarray, name: str = "range") -> np.ndarray:
        return (value >= p[name][0]) & (value <= p[name][1])

    def counted(flags: np.ndarray) -> np.ndarray:
        return flags[rows].sum(axis=1)

    steps = rows[:, 1:] - rows[:, :-1]
    if cid == "S01":
        return np.ones(len(rows), dtype=bool)
    if cid == "S02":
        return within((rows % 2).sum(axis=1))
    if cid == "S03":
        return within(rows.sum(axis=1, dtype=np.int32))
    if cid == "S04":
        run = longest = np.ones(len(rows), dtype=np.int8)
        for i in range(5):
            run = np.where(steps[:, i] == 1, run + 1, 1)
            longest = np.maximum(longest, run)
        return longest <= p["c"]
    if cid == "S05":
        return np.isin((rows > p["tau"]).sum(axis=1), list(p["big"]))
    if cid == "S06":
        hot, cold = past.hot_cold(p)
        return within(counted(hot), "hot_range") & within(counted(cold), "cold_range")
    if cid == "S07":
        return within(counted(past.flags(
            x for x in range(1, past.n + 1) if past.gap[x] >= p["theta"])))
    if cid == "S08":
        gaps = np.stack([rows[:, j] - rows[:, i] for i, j in combinations(range(6), 2)], axis=1)
        gaps.sort(axis=1)
        return within(1 + (gaps[:, 1:] != gaps[:, :-1]).sum(axis=1) - 5)
    if cid == "S09":
        digits = rows % 10
        most = np.zeros(len(rows), dtype=np.int64)
        for d in range(10):
            most = np.maximum(most, (digits == d).sum(axis=1))
        return most <= p["M"]
    if cid == "S10":
        sections = np.minimum((rows - 1) // 10, 4)
        counts = np.stack([(sections == s).sum(axis=1) for s in range(5)], axis=1)
        return (counts.max(axis=1) <= p["u"]) & ((counts > 0).sum(axis=1) >= p["v"])
    if cid == "S11":
        return within(rows[:, 5] - rows[:, 0])
    if cid == "S12":
        return (steps.min(axis=1) >= p["p"]) & (steps.max(axis=1) <= p["q"])
    if cid == "S13":
        often = past.frequent_pairs(p)
        hit = np.zeros(len(rows), dtype=bool)
        for i, j in combinations(range(6), 2):
            hit |= often[rows[:, i], rows[:, j]]
        return ~hit
    if cid == "S14":
        return within(counted(past.flags(past.previous)))
    raise ValueError("unknown condition")


def widened(before: Any, after: Any) -> bool:
    """SPEC 5.3: a relaxation step only ever lets more through."""
    for name, old in before.items():
        new = after[name]
        if new == old:
            continue
        if name.endswith("range"):
            fine = new[0] <= old[0] and new[1] >= old[1]
        elif name == "big":
            fine = set(new) >= set(old)
        elif name in ("c", "M", "u", "cmax", "q"):
            fine = new >= old
        else:
            fine = name in ("v", "p") and new <= old
        if not fine:
            return False
    return True


def judge_conditions(request: Any, response: Any, tickets: Any, past: Past,
                     bad: Counter[str]) -> None:
    """Suspended, relaxed and applied conditions of a response that has tickets."""
    lacking = {cid for cid, c in request.conditions.items()
               if c.enabled and past.lacking(cid, c.params)}
    bad["suspension_wrong"] += lacking != {s.condition for s in response.suspended}
    logged = {e.condition for e in response.relaxation_log}
    rows = np.array([t.main for t in tickets], dtype=np.int64)
    for cid, asked in request.conditions.items():
        final = response.applied_conditions[cid]
        if cid in lacking:
            bad["suspension_wrong"] += final.enabled or asked.locked
            continue
        if final != asked:
            bad["relaxation_wrong"] += (
                asked.locked or request.mode == "strict" or cid == "S01" or cid not in logged
                or (final.enabled and not asked.enabled)
                or not widened(asked.params, final.params))
        if final.enabled:
            bad["condition_violated"] += int((~holds(cid, final.params, rows, past)).sum())


def judge_tickets(request: Any, tickets: Any, bad: Counter[str]) -> None:
    """Each ticket is legal, and no two clash with one another."""
    n = request.game.n
    bad["illegal_ticket"] += sum(
        not (len(set(t.main)) == 6 and list(t.main) == sorted(t.main)
             and 1 <= t.main[0] and t.main[-1] <= n
             and (1 <= (t.second or 0) <= request.game.second_n if request.game.second_n
                  else t.second is None)) for t in tickets)
    for a, b in combinations(tickets, 2):
        bad["identical_tickets"] += set(a.main) == set(b.main)
        bad["overlap"] += request.h4_disjoint and bool(set(a.main) & set(b.main))
    if request.game.second_n and request.h6_second_disjoint:
        bad["overlap"] += len({t.second for t in tickets}) != len(tickets)


def judge(payload: dict[str, Any], past: Past, bad: Counter[str], info: Counter[str]) -> int:
    """Generate once and re-check everything; returns the number of tickets checked."""
    request, response = parse_request(payload), generate(payload)
    info["requests"] += 1
    status, tickets, m = response.status.value, response.tickets, request.m
    info["time_limited"] += response.diagnostics.limit_hit == "time_limit_ms"
    info["relaxed_requests"] += bool(response.relaxation_log)
    bad["request_refused"] += status == "INVALID_REQUEST"
    if not tickets:
        info["without_tickets"] += 1
        bad["ticket_count"] += status in ("FEASIBLE", "PARTIAL")
        return 0
    bad["ticket_count"] += not (status == "FEASIBLE" and len(tickets) == m
                                or status == "PARTIAL" and 0 < len(tickets) < m
                                and bool(response.shortfall_reason))
    judge_conditions(request, response, tickets, past, bad)
    judge_tickets(request, tickets, bad)
    bad["product_verifier_rejects"] += bool(verify_tickets(
        request, tickets, response.applied_conditions, suspended=response.suspended,
        partial=status == "PARTIAL"))
    return len(tickets)


def check_e1a(data: Path, game: str, work: Path) -> Result:
    history = latest(data, game)
    size, cap = len(history), 8 if game == "L" else 6
    bad: Counter[str] = Counter()
    info: Counter[str] = Counter()
    checked = 0

    def one(t: int, **settings: Any) -> None:
        nonlocal checked
        if Budget.spent():
            return
        checked += judge({"game": game, "m": TICKETS, "seed": t, "history": items(history[:t])}
                         | settings, Past(history[:t], POOL[game]), bad, info)

    # short histories first (conditions must be suspended), then spread over the long ones
    start = min(500, size)
    cuts = sorted({*(t for t in (0, 1, 30, 60) if t <= size), *spread(start, size, 14)})
    for t in cuts:
        one(t)
    locked = {f"S{i:02d}": {"locked": True} for i in range(1, 15)}
    for t in cuts[-2:]:
        one(t, m=cap)
        one(t, mode="strict", m=cap)
        one(t, conditions=locked)
    one(size, m=10, h4_disjoint=False)
    if game == "P":
        one(size, h6_second_disjoint=False)
    return checked, dict(bad), dict(info)


@lru_cache(maxsize=1)
def every_ticket(n: int) -> np.ndarray:
    """All C(n, 6) combinations, not taken from the product's enumerator."""
    flat = np.fromiter(chain.from_iterable(combinations(range(1, n + 1), 6)),
                       dtype=np.int8, count=comb(n, 6) * 6)
    return flat.reshape(-1, 6)


def check_e1b(data: Path, game: str, work: Path) -> Result:
    history = latest(data, game, 20)
    bad = Counter({"count_mismatch": 0, "joint_mismatch": 0, "not_counted": 0,
                   "suspension_wrong": 0})
    compared, combos = 0, every_ticket(POOL[game])
    for t in sorted({len(history), min(len(history), max(500, len(history) * 3 // 4))}):
        payload = {"game": game, "m": 1, "history": items(history[:t]), "time_limit_ms": 600_000}
        request, past = parse_request(payload), Past(history[:t], POOL[game])
        theirs = count_passes(payload)
        if theirs.error:
            bad["not_counted"] += 1
            continue
        active = {cid: c.params for cid, c in request.conditions.items()
                  if cid != "S01" and c.enabled and not past.lacking(cid, c.params)}
        bad["suspension_wrong"] += set(active) != set(theirs.pass_count_by_condition)
        counts = Counter(dict.fromkeys(active, 0))
        joint = 0
        for start in range(0, len(combos), CHUNK):
            part = combos[start:start + CHUNK].astype(np.int16)
            keep = np.ones(len(part), dtype=bool)
            for cid, params in active.items():
                passed = holds(cid, params, part, past)
                counts[cid] += int(passed.sum())
                keep &= passed
            joint += int(keep.sum())
        for cid in ("S06", "S07", "S13", "S14"):
            if cid in active:
                compared += 1
                bad["count_mismatch"] += counts[cid] != theirs.pass_count_by_condition.get(cid)
        compared += 1
        bad["joint_mismatch"] += joint != theirs.joint_count
    return compared, dict(bad), {"combinations": len(combos)}


# ---- G: prize tiers, written from SPEC 4.2 ----------------------------------------------

L7 = (("頭", 6, None), ("貳", 5, True), ("參", 5, False), ("肆", 4, True), ("伍", 4, False),
      ("陸", 3, True), ("普", 3, False))
L8 = (*L7[:6], ("柒", 2, True), L7[6])
P9 = (("頭", 6, True), ("貳", 6, False), ("參", 5, True), ("肆", 5, False), ("伍", 4, True),
      ("陸", 4, False), ("柒", 3, True), ("捌", 2, True), ("普", 1, True))
P10 = (*P9[:8], ("玖", 3, False), P9[8])
ERAS = {"L": ((96000001, 103000080, L7), (103000081, 112000116, L8), (113000001, None, L8)),
        "P": ((97000001, 99000071, P9), (99000072, 112000104, P10), (113000001, None, P10))}
SPEC_COUNTS = {L8: [1, 6, 252, 630, 12915, 17220, 172200, 229600],
               P10: [1, 7, 192, 1344, 7440, 52080, 99200, 539400, 694400, 1208256]}


def era(game: str, period: str) -> tuple[int, int | None, tuple] | None:
    if len(period) != 9 or not period.isdigit():
        return None
    number = int(period)
    return next((e for e in ERAS[game]
                 if number >= e[0] and (e[1] is None or number <= e[1])), None)


def rank(tiers: tuple, hits: int, extra: bool) -> int:
    return next((i for i, (_, h, e) in enumerate(tiers, 1)
                 if h == hits and (e is None or e == extra)), 0)


def rank_array(tiers: tuple, hits: np.ndarray, extra: np.ndarray) -> np.ndarray:
    lookup = np.array([[rank(tiers, h, e) for e in (False, True)] for h in range(7)])
    return lookup[hits, extra.astype(np.int8)]


def cell(game: str, hits: int, extra: bool) -> int:
    """How many equally likely (ticket, second number) pairs give this outcome."""
    if game == "L":
        return comb(6, hits) * comb(1, int(extra)) * comb(42, 6 - hits - extra) \
            if hits + extra <= 6 else 0
    return comb(6, hits) * comb(32, 6 - hits) * (1 if extra else 7)


def real_draws(data: Path, game: str) -> list[tuple[Any, ...]]:
    observed(data, game)
    found = sorted(key(row) for row in table(data, "canonical", game))
    if not found:
        raise Skip("no_data")
    return found


def check_g1(data: Path, game: str, work: Path) -> Result:
    known = [d for d in real_draws(data, game) if d[3] is not None and era(game, d[0])]
    if not known:
        raise Skip("no_cases")
    combos = every_ticket(POOL[game])
    mismatch, wrong_counts, graded, used = 0, 0, 0, 0
    for first, _, tiers in ERAS[game]:
        inside = [d for d in known if era(game, d[0])[0] == first]
        for period, _, main, extra in {d[0]: d for d in inside[:1] + inside[-1:]}.values():
            flags = np.zeros(POOL[game] + 1, dtype=np.int8)
            flags[list(main)] = 1
            tally = np.zeros(len(tiers) + 1, dtype=np.int64)
            used += 1
            for start in range(0, len(combos), CHUNK):
                part = combos[start:start + CHUNK]
                hits = flags[part].sum(axis=1, dtype=np.int8)
                if game == "L":
                    cases = [((part == extra).any(axis=1), 1)]
                else:  # one second number of eight is the drawn one
                    cases = [(np.zeros(len(part), dtype=bool), 7),
                             (np.ones(len(part), dtype=bool), 1)]
                for second, weight in cases:
                    mine = rank_array(tiers, hits, second)
                    theirs = prizes.grade(game, period, hits, second)
                    mismatch += int((mine != theirs).sum())
                    tally += weight * np.bincount(mine, minlength=len(tiers) + 1)
                    graded += len(part)
            exact = [sum(cell(game, h, e) for h in range(7) for e in (False, True)
                         if rank(tiers, h, e) == r) for r in range(1, len(tiers) + 1)]
            wrong_counts += tally[1:].tolist() != SPEC_COUNTS.get(tiers, exact)
    return graded, {"grade_mismatch": mismatch, "tier_count_wrong": wrong_counts}, {"draws": used}


def check_g2(data: Path, game: str, work: Path) -> Result:
    """Real draws against the numbers of the draws up to and including themselves."""
    found = real_draws(data, game)
    bad = Counter({"grade_mismatch": 0, "page_mismatch": 0, "own_numbers_not_top": 0})
    pairs, unverified, judged = 0, 0, 0
    for i, (period, _, main, extra) in enumerate(found):
        if extra is None or len(period) != 9:
            continue
        tickets = [(d[2], d[3]) for d in found[max(0, i - 40):i + 1] if d[3] is not None]
        hits = np.array([len(set(t) & set(main)) for t, _ in tickets], dtype=np.int8)
        second = np.array([extra in t if game == "L" else s == extra for t, s in tickets])
        rule = era(game, period)
        mine = [-1 if rule is None else rank(rule[2], int(h), bool(e))
                for h, e in zip(hits, second)]
        theirs = prizes.grade(game, period, hits, second).tolist()
        bad["grade_mismatch"] += sum(a != b for a, b in zip(mine, theirs))
        bad["own_numbers_not_top"] += theirs[-1] != (-1 if rule is None else 1)
        records = [{"main": list(t), "second": None if game == "L" else s} for t, s in tickets]
        page_hits, page_bonus = ui_prize.match(game, records, list(main), extra)
        labels = ui_prize.tier_labels(game, period, page_hits, page_bonus)
        names = [ui_prize.TIER_UNVERIFIED if r < 0 else
                 ui_prize.NOT_WON if r == 0 else rule[2][r - 1][0] + "獎" for r in mine]
        bad["page_mismatch"] += (page_hits != hits.tolist() or page_bonus != second.tolist()
                                 or labels != names)
        pairs += len(tickets)
        judged += 1
        unverified += rule is None
    return pairs, dict(bad), {"draws": judged, "draws_without_table": unverified}


# ---- B: walk-forward ---------------------------------------------------------------------

class Recorder(EngineStrategy):
    """The product strategy, noting what it was handed."""

    def __init__(self, settings: dict[str, Any]) -> None:
        super().__init__(settings)
        self.seen: list[tuple[tuple[Draw, ...], str]] = []

    def __call__(self, past: tuple[Draw, ...], period: str) -> list[Any]:
        self.seen.append((past, period))
        return super().__call__(past, period)


def settings_of(game: str) -> dict[str, Any]:
    return {"game": game, "m": TICKETS, "seed": 1}


def bounded(strategy: EngineStrategy) -> bool:
    return bool(strategy.time_limited or strategy.refine_limited)


def check_b1(data: Path, game: str, work: Path) -> Result:
    history = latest(data, game, 70)
    size, warmup = len(history), len(history) - min(15, len(history) - 50)
    settings = settings_of(game)
    whole_run = Recorder(settings)
    result = walk_forward(game, history, whole_run, warmup=warmup)
    bad = Counter({"handed_more_than_past": 0, "changed_by_later_draws": 0,
                   "changed_without_judged_draw": 0, "comparison_blind": 0})
    bad["handed_more_than_past"] = sum(
        past != history[:t] or period != history[t].period
        for t, (past, period) in zip(range(warmup, size), whole_run.seen))
    bad["handed_more_than_past"] += len(whole_run.seen) != size - warmup
    compared, skipped, sensitive = 0, 0, 0
    for t in spread(warmup, size - 1, 6):
        if Budget.spent():
            continue
        full = result.periods[t - warmup]
        if full.time_limited or full.refine_limited:
            skipped += 1
            continue
        strategy = EngineStrategy(settings)  # later draws cut off
        again = walk_forward(game, history[:t + 1], strategy, warmup=t)
        if not bounded(strategy):
            compared += 1
            bad["changed_by_later_draws"] += again.periods[0].tickets != full.tickets
        strategy = EngineStrategy(settings)  # the judged draw is not there at all
        direct = tuple(strategy(history[:t], history[t].period))
        if not bounded(strategy):
            compared += 1
            bad["changed_without_judged_draw"] += direct != full.tickets
        # the comparison must be able to see a change: a shorter real past, same seed
        sensitive += tuple(EngineStrategy(settings)(history[:t - 1],
                                                    history[t].period)) != full.tickets
    bad["comparison_blind"] = int(compared > 0 and sensitive == 0)
    return compared, dict(bad), {"judged_periods": size - warmup, "not_comparable": skipped}


def check_b2(data: Path, game: str, work: Path) -> Result:
    history = latest(data, game, 70)
    runs = []
    for _ in range(2):
        runs.append(walk_forward(game, history, EngineStrategy(settings_of(game)),
                                 warmup=len(history) - min(6, len(history) - 50)))
    pairs = [(a, b) for a, b in zip(runs[0].periods, runs[1].periods)
             if not (a.time_limited or a.refine_limited or b.time_limited or b.refine_limited)]
    text = "".join(f"{d.period},{d.date},{','.join(map(str, sorted(d.main)))},"
                   f"{'' if d.extra is None else d.extra}\n" for d in history)
    digest = hashlib.sha256(text.encode()).hexdigest()
    bad = {"rerun_differs": sum(a != b for a, b in pairs),
           "history_hash_wrong": sum(r.history_hash != digest for r in runs)}
    return len(pairs), bad, {"not_comparable": len(runs[0].periods) - len(pairs)}


def grade_wiring(game: str, segment: tuple[Draw, ...], result: Any, bad: Counter[str]) -> int:
    judged = segment[result.warmup:]
    bad["period_wiring"] += [p.period for p in result.periods] != [d.period for d in judged]
    tiers: Counter[tuple[str, str]] = Counter()
    counts = [0] * 7
    total = 0
    for p, draw in zip(result.periods, judged):
        hits = tuple(len(set(t.main) & set(draw.main)) for t in p.tickets)
        extra = None if draw.extra is None else tuple(
            draw.extra in t.main if game == "L" else t.second == draw.extra for t in p.tickets)
        rule = era(game, draw.period)
        bad["hits_wrong"] += p.hits != hits or p.extra_hits != extra
        bad["table_wrong"] += (None if p.table is None else int(p.table.first_period)) != (
            None if rule is None else rule[0])
        ranks = None
        if rule is not None and extra is not None:
            ranks = tuple(rank(rule[2], h, e) for h, e in zip(hits, extra))
            for r, (name, _, _) in enumerate(rule[2], 1):
                tiers[f"{rule[0]:09d}", name + "獎"] += ranks.count(r)
        bad["rank_wrong"] += p.ranks != ranks
        for h in hits:
            counts[h] += 1
        total += len(hits)
    bad["totals_wrong"] += (
        dict(tiers) != result.tier_counts() or counts != result.hit_counts()
        or sum(h * c for h, c in enumerate(counts)) != result.total_hits
        or result.unverified_periods != [d.period for d in judged if not era(game, d.period)]
        or result.missing_extra_periods != [d.period for d in judged if d.extra is None])
    return total


def walks(data: Path, game: str, need: int = 2):  # type: ignore[no-untyped-def]
    """Random-ticket walks over every run, and a short engine walk over the newest."""
    found = segments(data, game)
    for segment in found:
        if len(segment) >= need:
            yield segment, walk_forward(game, segment, random_strategy(game, TICKETS, 1),
                                        warmup=1)
    newest = found[-1]
    if len(newest) >= 70:
        yield newest, walk_forward(game, newest, EngineStrategy(settings_of(game)),
                                   warmup=len(newest) - 6)


def check_b3(data: Path, game: str, work: Path) -> Result:
    bad = Counter({"period_wiring": 0, "hits_wrong": 0, "table_wrong": 0, "rank_wrong": 0,
                   "totals_wrong": 0})
    cases, runs = 0, 0
    for segment, result in walks(data, game):
        cases += grade_wiring(game, segment, result, bad)
        runs += 1
    if not runs:
        raise Skip("insufficient_history")
    return cases, dict(bad), {"walks": runs}


def near(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-8, abs_tol=1e-8)


def law_matches(law: Any, mean: float, variance: float | None) -> bool:
    values = law.offset + np.arange(law.pmf.size)
    found = float((values * law.pmf).sum())
    spread_of = float(((values - found) ** 2 * law.pmf).sum())
    return (near(float(law.pmf.sum()), 1.0) and near(found, mean) and near(law.expected, mean)
            and (variance is None or math.isclose(spread_of, variance, rel_tol=1e-6,
                                                  abs_tol=1e-6)))


def check_b4(data: Path, game: str, work: Path) -> Result:
    n = POOL[game]
    bad = Counter({"mean_or_variance_wrong": 0, "tier_keys_wrong": 0, "test_wrong": 0})
    cases, runs = 0, 0
    every = comb(n, 6) * (1 if game == "L" else 8)
    for segment, result in walks(data, game, 50):
        base = exact_baseline(result)
        runs += 1
        share = [6 * len(p.tickets) / n for p in result.periods]
        mean = sum(6 * k for k in share)
        variance = sum(6 * k * (1 - k) * (n - 6) / (n - 1) for k in share)
        bad["mean_or_variance_wrong"] += not law_matches(base.total_hits, mean, variance)
        with_extra = [p for p in result.periods if p.extra_hits is not None]
        odds = [6 * len(p.tickets) / n if game == "L" else len(p.tickets) / 8
                for p in with_extra]
        bad["mean_or_variance_wrong"] += not law_matches(
            base.extra_hits, sum(odds), sum(q * (1 - q) for q in odds))
        cases += 2
        observed_tiers = result.tier_counts()
        bad["tier_keys_wrong"] += set(base.tiers) != set(observed_tiers)
        for (first, name), law in base.tiers.items():
            expected = 0.0
            for p in with_extra:
                rule = era(game, p.period)
                if rule is None or f"{rule[0]:09d}" != first:
                    continue
                wanted = next(i for i, t in enumerate(rule[2], 1) if t[0] + "獎" == name)
                expected += len(p.tickets) * sum(
                    cell(game, h, e) for h in range(7) for e in (False, True)
                    if rank(rule[2], h, e) == wanted) / every
            bad["mean_or_variance_wrong"] += not law_matches(law, expected, None)
            cases += 1
        found = compare(result, base)
        laws = [base.total_hits, *([base.extra_hits] if with_extra else []),
                *(base.tiers.get(k) for k in observed_tiers)]
        seen = [result.total_hits, *([result.total_extra_hits] if with_extra else []),
                *observed_tiers.values()]
        bad["test_wrong"] += len(found) != len(seen)
        for one, law, value in zip(found, laws, seen):
            at = value - law.offset
            p_value = min(1.0, 2 * min(float(law.pmf[max(at, 0):].sum()),
                                       float(law.pmf[:max(at + 1, 0)].sum())))
            bad["test_wrong"] += (one.observed != value
                                  or (one.method == "exact" and not near(one.p_value, p_value))
                                  or one.significant != (one.p_value < 0.05 / len(found)))
    if not runs:
        raise Skip("insufficient_history")
    return cases, dict(bad), {"walks": runs}


# ---- S: statistics, written from SPEC 4.1 and 6.1 ----------------------------------------

def chi2_tail(x: float, df: int) -> float:
    """Regularised upper gamma Q(df/2, x/2): series below the mean, continued fraction above."""
    a, z = df / 2, x / 2
    if z <= 0:
        return 1.0
    scale = math.exp(a * math.log(z) - z - math.lgamma(a))
    if z < a + 1:
        term = total = 1 / a
        for i in range(1, 10_000):
            term *= z / (a + i)
            total += term
            if term < total * 1e-16:
                break
        return 1 - scale * total
    b = z + 1 - a
    c, d = 1e300, 1 / b
    result = d
    for i in range(1, 10_000):
        step = -i * (i - a)
        b += 2
        d = 1 / (step * d + b)
        c = b + step / c
        result *= d * c
        if abs(d * c - 1) < 1e-16:
            break
    return scale * result


def plain_main(history: tuple[Draw, ...], n: int) -> dict[str, Any]:
    rows = [sorted(d.main) for d in history]
    total, numbers = len(rows), range(1, n + 1)
    frequency = Counter(x for r in rows for x in r)
    last = {x: i for i, r in enumerate(rows) for x in r}
    starts = [z for z in (1, 11, 21, 31, 41) if z <= n]
    zones = [Counter(sum(x >= z for z in starts) - 1 for x in r) for r in rows]
    pairs = Counter(p for r in rows for p in combinations(r, 2))
    runs = []
    for r in rows:
        best = run = 1
        for a, b in zip(r, r[1:]):
            run = run + 1 if b == a + 1 else 1
            best = max(best, run)
        runs.append(best)

    def tally(values: list[int], low: int, high: int) -> list[int]:
        seen = Counter(values)
        return [seen[v] for v in range(low, high + 1)]

    return {
        "periods": total,
        "first_period": history[0].period, "last_period": history[-1].period,
        "first_date": history[0].date, "last_date": history[-1].date,
        "frequency": {x: frequency[x] for x in numbers},
        "gaps": {x: total - 1 - last[x] if x in last else None for x in numbers},
        "never_seen": [x for x in numbers if x not in last],
        "odd_counts": tally([sum(x % 2 for x in r) for r in rows], 0, 6),
        "sums": dict(Counter(sum(r) for r in rows)),
        "longest_runs": tally(runs, 1, 6),
        "zone_numbers": [sum(z[i] for z in zones) for i in range(len(starts))],
        "zones_used": tally([len(z) for z in zones], 1, 5),
        "zone_peaks": tally([max(z.values()) for z in zones], 1, 6),
        "cooccurrence": [[0 if i == j else pairs[min(i, j), max(i, j)] for j in numbers]
                         for i in numbers],
    }


def check_s1(data: Path, game: str, work: Path) -> Result:
    found, n = segments(data, game), POOL[game]
    newest, longest = found[-1], max(found, key=len)
    bad: Counter[str] = Counter()
    compared = 0
    for history in (longest, newest, newest[-50:], newest[-500:]):
        got = main_statistics(history, game)
        mine = plain_main(history, n)
        bad["error"] += got.error is not None
        if got.error:
            continue
        for name, value in mine.items():
            bad[name] += getattr(got, name) != value
        bad["sum_mean"] += not near(got.sum_mean, sum(map(sum, (d.main for d in history)))
                                    / len(history))
        expected = len(history) * 6 / n
        q = sum((mine["frequency"][x] - expected) ** 2 for x in range(1, n + 1)) / expected
        q_star = q * (n - 1) / (n - 6)
        u = got.uniformity
        bad["uniformity"] += not (near(u.expected, expected) and near(u.q, q)
                                  and near(u.q_star, q_star) and u.df == n - 1
                                  and near(u.p_value, chi2_tail(q_star, n - 1))
                                  and u.low_expected == (expected < 5))
        compared += len(mine) + 2
    return compared, dict(bad), {}


def plain_extra(history: tuple[Draw, ...], game: str, window: int) -> dict[str, Any]:
    pool = EXTRA_POOL[game]
    hot_n, cold_n, theta, r = (9, 14, 10, 2) if game == "L" else (2, 3, 10, 1)
    values = [d.extra for d in history]
    recent = history[-window:] if window else history
    drawn = [d.extra for d in recent]
    known = [v for v in drawn if v is not None]
    last = {v: i for i, v in enumerate(values) if v is not None}
    numbers = range(1, pool + 1)
    frequency = {x: known.count(x) for x in numbers}
    gaps = {x: len(values) - 1 - last[x] if x in last else None for x in numbers}

    def age(x: int) -> int:
        return len(values) if gaps[x] is None else gaps[x]

    order = sorted(numbers, key=lambda x: (-frequency[x], age(x), x))
    enough = len(history) >= (window or 20)
    pairs = [(a, b) for a, b in zip(drawn, drawn[1:]) if a is not None and b is not None]
    near_by = sum(1 <= abs(a - b) <= r for a, b in pairs)
    same = sum(a == b for a, b in pairs)
    return {
        "history_periods": len(values), "history_missing": values.count(None),
        "window_periods": len(recent), "sample_periods": len(known),
        "missing_periods": len(recent) - len(known),
        "first_period": recent[0].period, "last_period": recent[-1].period,
        "first_date": recent[0].date, "last_date": recent[-1].date,
        "frequency": frequency, "gaps": gaps,
        "never_seen": [x for x in numbers if x not in last],
        "overdue": [x for x in numbers if age(x) >= theta],
        "hot": order[:hot_n] if enough else None, "cold": order[-cold_n:] if enough else None,
        "pair_count": len(pairs), "neighbour_hits": near_by, "repeat_hits": same,
        "neighbour_rate": near_by / len(pairs) if pairs else None,
        "repeat_rate": same / len(pairs) if pairs else None,
    }


def check_s2(data: Path, game: str, work: Path) -> Result:
    history = latest(data, game)
    bad: Counter[str] = Counter()
    compared = 0
    for window in (0, 20, 50, 100, 500):
        got = extra_statistics(history, game, {"W": window})
        drawn = history[-window:] if window else history
        if all(d.extra is None for d in drawn):
            bad["missing_not_reported"] += got.error is None
            continue
        bad["error"] += got.error is not None
        if got.error:
            continue
        for name, value in plain_extra(history, game, window).items():
            bad[name] += getattr(got, name) != value
            compared += 1
    return compared, dict(bad), {}


CHECKS: dict[str, Callable[[Path, str, Path], Result]] = {
    "D1": check_d1, "D2": check_d2, "D3": check_d3, "D4": check_d4, "D5": check_d5,
    "D6": check_d6, "K1": check_k1,
    "E1a": check_e1a, "E1b": check_e1b, "G1": check_g1, "G2": check_g2, "B1": check_b1,
    "B2": check_b2, "B3": check_b3, "B4": check_b4, "S1": check_s1,
    "S2": check_s2}


def run(check: str, game: str, data: Path, work: Path,
        seconds: float = math.inf) -> dict[str, Any]:
    """A check with no case to run, or with cases left out or refused, is SKIP, never PASS."""
    Budget.until, Budget.left_out = time.monotonic() + 0.7 * seconds, 0
    try:
        executed, bad, info = CHECKS[check](data, game, work)
    except Skip as exc:
        return {"status": "SKIP", "reason": str(exc)}
    failures = {code: int(count) for code, count in bad.items() if count}
    # D5, D6: a yearly file the product refused was not checked
    reason = ("time_limit" if Budget.left_out else "files_rejected" if info.get("files_rejected")
              else None if executed else "no_cases")
    status = "FAIL" if failures else "SKIP" if reason else "PASS"
    counts = {code: int(count) for code, count in info.items()}
    if Budget.left_out:
        counts["cases_left_out"] = Budget.left_out
    return {"status": status, "executed": int(executed), "failures": failures,
            "counts": counts, **({"reason": reason} if reason else {})}

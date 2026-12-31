"""One update run (T-39): index -> yearly archives -> import.

Members and columns come from ``layout.py`` (``official_plan``). A caller may
override them with an import plan::

    {"date_format": "...",
     "games": {"L": {"member": "<glob>", "mapping": {...}, "first_period": "..."}}}

``first_period`` is optional. Re-running is safe: stored years are not fetched
again (except the latest one and years with detectable gaps). Every stored ZIP is
imported on every run: the merge is idempotent, and the data itself is then the
only record of what was imported, so deleted observations come back.

A file that cannot be imported is recorded per year and game and the others go
on. Such a year is listed in ``import_failures.json`` and is not fetched again
just because its rows are missing (``years --refresh`` does that by hand).

The platform's index is a snapshot. In a year it does not list yet, the agency's own API is
asked for that year's link, also in a run for years given by hand; whatever it answers, the
known years are updated as usual. If the index cannot be fetched (not a refusal or a request
to wait), the link lists saved by earlier runs are used and the run names the failure.

After an HTTP 401, 403 or 451 (or an unreadable Retry-After) nothing is requested until the
next draw falls due; a readable Retry-After is waited out in full. Both are kept
in ``request_hold.json``, so later runs and restarts wait too. One exception: after a
refusal by the agency the same run still reads the known years from their own site.
"""
from __future__ import annotations

import fnmatch
import json
import math
import os
import urllib.error
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import partial
from pathlib import Path

from . import draws, quality, routine
from .archive import ArchiveError, read_members
from .download import (
    MAX_CRAWL_DELAY, SOURCE_ID, download_years, read_recorded, robots_rules)
from .due import TAIPEI, next_due, stored_dates, unfinished_years, year_end_draw
from .fetch import (
    PLATFORM_INDEX_URL, YEAR_INDEX_URL, AccessDenied, FetchError, Fetcher,
    parse_retry_after)
from .index import parse_index, parse_year_link
from .layout import DATE_FORMAT, LAYOUT
from .provenance import INDEX_SOURCE
from .schedule import CALENDARS
from .store import (
    intact, now_utc, read_manifest, recorded, save_raw, unfinished_line, write_atomic)

# The agency answers slowly: its reply was not finished in 30 s from the NAS (2026-12-25).
AGENCY_TIMEOUT = 90.0
HOLD_FILE = "request_hold.json"
REFUSALS = (401, 403, 451)  # the source says no: wait for the next period
# A new year's link may well be missing in its first weeks; after that it is a problem.
NEW_YEAR_GRACE = timedelta(days=31)
NEW_YEAR_PROBLEMS = ("failed", "unlisted")


@dataclass(frozen=True)
class GamePlan:
    member: str
    mapping: dict[str, str]
    date_format: str
    first_period: str | None


def official_plan() -> dict[str, GamePlan]:
    return {game: GamePlan(member, dict(mapping), DATE_FORMAT, None)
            for game, (member, mapping) in LAYOUT.items()}


def load_plan(raw: bytes) -> dict[str, GamePlan]:
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        plan = {
            game: GamePlan(entry["member"], entry["mapping"], data["date_format"],
                           entry.get("first_period"))
            for game, entry in data["games"].items()
        }
    except (UnicodeDecodeError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"unreadable import plan: {exc!r}") from exc
    valid = bool(plan) and all(
        game in draws.GAMES and isinstance(p.member, str) and isinstance(p.date_format, str)
        and isinstance(p.mapping, dict)
        and all(isinstance(column, str) for column in p.mapping.values())
        and (p.first_period is None or isinstance(p.first_period, str))
        for game, p in plan.items())
    if not valid:
        raise ValueError("import plan needs string date_format and games L/P with string "
                         "member, mapping values and optional first_period")
    return plan


def parse_years(text: str) -> list[int]:
    """``"115"`` or ``"96-115"`` (ROC years)."""
    first, _, last = text.partition("-")
    wanted = list(range(int(first), int(last or first) + 1))
    if not wanted:
        raise ValueError(f"empty year range {text!r}")
    return wanted


def import_csv(
    data_dir: Path, game: str, raw: bytes, source_id: str, origin: str,
    mapping: dict[str, str], date_format: str, first_period: str | None,
) -> tuple[dict[str, object], int]:
    """Validate one file, add it to the observations, rebuild the derived files.

    Returns the health report and the number of observations this file added.
    """
    incoming = draws.normalise(draws.read_csv(raw), game, mapping, date_format,
                               source_id, now_utc())
    name = f"draws_{game}.csv"
    log = data_dir / "observations" / name
    existing = draws.load_canonical(log.read_bytes()) if log.exists() else None
    observations = quality.union(existing, incoming)
    # May reject the arguments, so it runs before any write.
    resolved, report = quality.assess(observations, first_period=first_period)
    if not recorded(data_dir, raw, source_id, origin):
        save_raw(data_dir, raw, source_id, origin)
    for folder, frame in (("observations", observations), ("quarantine", resolved.quarantine),
                          ("canonical", resolved.clean[list(draws.CANONICAL)])):
        write_atomic(data_dir / folder / name, frame.to_csv(index=False).encode("utf-8"))
    return report, len(observations) - (0 if existing is None else len(existing))


def _observations(data_dir: Path, game: str):  # type: ignore[no-untyped-def]
    path = data_dir / "observations" / f"draws_{game}.csv"
    return draws.load_canonical(path.read_bytes()) if path.exists() else None


def years_with_gaps(data_dir: Path, latest: int) -> set[int]:
    """ROC years worth fetching again: inner gaps, or short of the calendar's count."""
    found: set[int] = set()
    for game in draws.GAMES:
        frame = _observations(data_dir, game)
        if frame is None or frame.empty:
            continue
        gaps = draws.missing_periods(frame["period"])
        if gaps is None:
            continue
        found.update(int(g.split(":")[0]) if ":" in g else int(g) // 1_000_000 for g in gaps)
        numbers = frame["period"].astype("int64")
        for year, last in (numbers % 1_000_000).groupby(numbers // 1_000_000).max().items():
            end = CALENDARS[game].year_end(int(year) + 1911) if year < latest else None
            if end and end[0] > last:
                found.add(int(year))
    return found


def _expected(game: str, roc_year: int) -> bool:
    """Should a yearly file of this year hold the game at all?"""
    launch = CALENDARS[game].launch
    return launch is None or roc_year + 1911 >= launch.year


def _failure(item: dict[str, str], game: str, exc: Exception) -> dict[str, str]:
    # Only our own messages are kept: they name rows and columns, never cells.
    known = isinstance(exc, (draws.DataError, ArchiveError))
    return {"year": item["year"], "game": game, "sha256": item["sha256"],
            "error": type(exc).__name__,
            "reason": str(exc)[:300] if known else "details withheld"}


def _import_archives(
    data_dir: Path, items: list[dict[str, str]], plan: dict[str, GamePlan]
) -> dict[str, object]:
    """One bad file never stops the others; disk errors still abort the run."""
    imported: list[str] = []
    missing: list[str] = []
    failures: list[dict[str, str]] = []
    for item in items:
        try:
            raw, source_id = read_recorded(data_dir, item["sha256"])
            members = read_members(raw)
        except OSError:
            raise
        except Exception as exc:
            failures.append(_failure(item, "", exc))
            continue
        for game, entry in plan.items():
            try:
                names = [n for n in members if fnmatch.fnmatchcase(n, entry.member)]
                if len(names) > 1:
                    raise draws.DataError(f"plan matches several members {names}")
                if not names:
                    if _expected(game, int(item["year"])):
                        raise draws.DataError("no member matches the plan")
                    missing.append(f"{item['year']}:{game}")
                    continue
                _, added = import_csv(
                    data_dir, game, members[names[0]], source_id,
                    f"{item['sha256']}!{names[0]}", entry.mapping, entry.date_format,
                    entry.first_period)
            except OSError:
                raise
            except Exception as exc:
                failures.append(_failure(item, game, exc))
                continue
            if added:
                imported.append(f"{item['year']}:{game}")
    return {"imported": imported, "no_member": missing, "failures": failures}


def _failed_years(path: Path) -> dict[str, str]:
    """``year -> sha256`` of files that did not import last time."""
    try:
        data = json.loads(path.read_text("utf-8"))
        return {str(int(year)): str(sha) for year, sha in data.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def _health(data_dir: Path, plan: dict[str, GamePlan]) -> dict[str, object]:
    keys = ("rows", "verified_rows", "earliest", "latest", "missing", "status", "notes")
    out: dict[str, object] = {}
    for game, entry in plan.items():
        frame = _observations(data_dir, game)
        if frame is not None:
            report = quality.assess(frame, first_period=entry.first_period)[1]
            out[game] = {key: report[key] for key in keys}
    return out


def _now() -> datetime:
    return datetime.now(timezone.utc)


def timing() -> tuple[str, float]:
    """(draw time, delay hours): the NAS settings, if set."""
    return (os.environ.get("LOTTO_DRAW_TIME", routine.DRAW_TIME),
            float(os.environ.get("LOTTO_DELAY_HOURS", routine.DELAY_HOURS)))


def _next_period(data_dir: Path, now: datetime) -> datetime:
    """When the next draw of either game falls due."""
    draw_time, delay = timing()
    try:
        changes = routine.load_exceptions(data_dir)
    except ValueError:  # a bad hand entry must not lose the hold
        changes = {}
    return (next_due(now, changes, draw_time=draw_time, delay_hours=delay)
            or now + timedelta(days=7))


def _held_until(path: Path) -> float:
    return float(json.loads(path.read_text("utf-8"))["until"])


def _record_hold(data_dir: Path, exc: FetchError) -> None:
    cause = exc.__cause__
    refused = isinstance(cause, urllib.error.HTTPError) and cause.code in REFUSALS
    wait = (parse_retry_after((cause.headers or {}).get("Retry-After")) if refused
            else exc.retry_after)
    now = _now()
    ends = []
    if refused or wait == math.inf:
        ends.append(_next_period(data_dir, now).timestamp())
    if wait is not None and wait < math.inf:
        ends.append(now.timestamp() + wait)
    path = data_dir / HOLD_FILE
    # Never shorten a wait another site asked for in the same run.
    if ends and (not path.exists() or max(ends) > _held_until(path)):
        write_atomic(path,
                     json.dumps({"until": max(ends), "after": str(exc)}).encode("utf-8"))


@contextmanager
def request_hold(data_dir: Path) -> Iterator[None]:
    """Around every request: refuse while on hold, and start one when told to."""
    path = data_dir / HOLD_FILE
    if path.exists():
        try:
            end = datetime.fromtimestamp(_held_until(path), timezone.utc)
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            raise AccessDenied(
                f"{HOLD_FILE} is unreadable; nothing requested until it is removed") from exc
        if _now() < end:
            raise AccessDenied(f"on hold until {end.isoformat()} ({HOLD_FILE}); "
                               "nothing requested")
    try:
        yield
    except FetchError as exc:
        _record_hold(data_dir, exc)
        raise


def _unfinished_year(data_dir: Path, latest: int) -> set[int]:
    """ROC years before ``latest`` whose last expected draw is not stored: the one before
    it once ``latest`` has begun, and any older one with stored draws.

    ``years_with_gaps`` cannot see this where no official year end is known (P). Only years
    the index lists are fetched, each once per run.
    """
    today = _now().astimezone(TAIPEI).date()
    new_year = date(latest + 1911, 1, 1)
    previous, found = new_year.year - 1, set()
    changes = routine.load_exceptions(data_dir)
    for game, calendar in CALENDARS.items():
        expects = partial(routine.expects_draw, game, calendar, changes=changes[game])
        stored = set(stored_dates(data_dir, game))
        found |= {year - 1911 for year in unfinished_years(stored, expects, previous)}
        last = year_end_draw(expects, previous)
        if today >= new_year and last and last not in stored:
            found.add(latest - 1)
    return found


def _links(frame) -> dict[int, str]:  # type: ignore[no-untyped-def]
    """``ROC year -> link`` of the authorised links of a parsed index."""
    rows = frame[frame["downloadable"]]
    return {int(y): url for y, url in zip(rows["資料所屬年度"], rows["下載連結"])}


def _saved(data_dir: Path, origin: str) -> Iterator[bytes]:
    """The intact answers from ``origin`` that earlier runs saved, newest first."""
    for entry in reversed(read_manifest(data_dir)):
        if (entry.get("source_id"), entry.get("origin")) == (INDEX_SOURCE, origin):
            path = data_dir / "raw" / f"{entry['sha256']}.bin"
            if intact(path, entry["sha256"]):
                yield path.read_bytes()


def _saved_links(data_dir: Path, year: int) -> tuple[dict[int, str], dict[int, str]]:
    """(the platform's list as last saved, the agency's saved links of later years up to
    ``year``). Both are read from stored answers and checked again; nothing is guessed."""
    listed: dict[int, str] = {}
    for raw in _saved(data_dir, PLATFORM_INDEX_URL):
        try:
            listed = _links(parse_index(raw))
        except ValueError:
            continue
        if listed:
            break
    later: dict[int, str] = {}
    for wanted in range(max(listed, default=year) + 1, year + 1):
        for raw in _saved(data_dir, YEAR_INDEX_URL.format(year=wanted)):
            try:
                link = parse_year_link(raw, wanted)
            except (ValueError, AccessDenied):
                continue
            later |= {wanted: link} if link else {}
            break  # the newest readable answer is the one that counts
    return listed, later


def ask_agency(fetcher: Fetcher, year: int) -> tuple[str | None, bytes]:
    """The agency's link of a year (None if it lists none) and its raw answer."""
    url, usual = YEAR_INDEX_URL.format(year=year), fetcher.timeout
    fetcher.timeout = max(usual, AGENCY_TIMEOUT)
    try:
        rules = robots_rules(fetcher, url)
        if rules.crawl_delay > MAX_CRAWL_DELAY or not rules.can_fetch(url):
            raise AccessDenied(f"robots.txt disallows {url} or asks for too long a delay")
        fetcher.min_interval = max(fetcher.min_interval, rules.crawl_delay)
        raw = fetcher.get(url)
    finally:
        fetcher.timeout = usual
    return parse_year_link(raw, year), raw


def _ordered_years(wanted: list[int] | None, available: dict[int, str]) -> list[int]:
    """The years of one run, newest first; ValueError if one has no authorised link."""
    wanted = sorted(wanted or available, reverse=True)  # newest first
    absent = [y for y in wanted if y not in available]
    if absent:
        raise ValueError(f"index offers no authorised link for years {absent}")
    return wanted


def _refresh_years(latest: int, behind: set[int], failed: dict[str, str]) -> set[int]:
    """Stored years to fetch again: the latest, and those behind that did not fail to import."""
    return {latest} | (behind - {int(y) for y in failed})


def _still_failed(failed: dict[str, str], items: list[dict[str, str]],
                  failures: list[dict[str, str]]) -> dict[str, str]:
    """``year -> sha256`` to remember: earlier ones not in this run, and this run's."""
    done = {item["year"] for item in items}
    kept = {year: sha for year, sha in failed.items() if year not in done}
    kept |= {f["year"]: f["sha256"] for f in failures}
    return kept


def run_update(
    fetcher: Fetcher, data_dir: Path, wanted: list[int] | None,
    plan: dict[str, GamePlan] | None,
) -> dict[str, object]:
    """Raises on the first refusal or failure; what was already stored is kept. A yearly
    file that alone cannot be had is listed in ``download_failures`` instead."""
    if not quality.SOURCES[SOURCE_ID].download_confirmed:
        raise AccessDenied("yearly files: download not confirmed in quality.SOURCES")
    year, new_year, refusal = _now().astimezone(TAIPEI).year - 1911, "", None
    problem = ""  # one of NEW_YEAR_PROBLEMS: the run goes on, `status` names it
    index_note = ""  # why the saved lists stand in for the index; `status` names it too
    try:
        with request_hold(data_dir):
            raw_index = fetcher.get(PLATFORM_INDEX_URL)
    except FetchError as exc:
        # A refusal or a request to wait ends the run as before; nothing goes round it.
        if isinstance(exc, AccessDenied) or exc.status == 429 or exc.retry_after is not None:
            raise
        available, later = _saved_links(data_dir, year)
        if not available:
            raise
        index_note = f"{type(exc).__name__}: {exc}"
    else:
        frame = parse_index(raw_index)
        save_raw(data_dir, raw_index, INDEX_SOURCE, PLATFORM_INDEX_URL)
        available, later = _links(frame), {}
        if not available:
            raise ValueError("index offers no authorised link")
    listed = max(available)  # by the platform's list
    available |= later
    if year > listed:
        try:
            link, raw = ask_agency(fetcher, year)
            save_raw(data_dir, raw, INDEX_SOURCE, YEAR_INDEX_URL.format(year=year))
            new_year = f"{year}: {'listed' if link else 'not listed yet'}"
            available |= {year: link} if link else {}
            since_new_year = _now().astimezone(TAIPEI).date() - date(year + 1911, 1, 1)
            if not link and since_new_year > NEW_YEAR_GRACE:
                problem = "unlisted"
        except (FetchError, ValueError) as exc:
            new_year = f"{year}: {type(exc).__name__}: {exc}"
            refusal = exc if isinstance(exc, FetchError) else None
            problem = "failed"
    try:  # whatever fails from here on, a refusal by the agency is still recorded
        wanted = _ordered_years(wanted, available)
        latest = max(available)
        failed_file = data_dir / "import_failures.json"
        failed = _failed_years(failed_file)
        behind = years_with_gaps(data_dir, latest) | _unfinished_year(data_dir, latest)
        refresh = _refresh_years(latest, behind, failed)
        missed: list[dict[str, str]] = []
        with request_hold(data_dir):
            items = download_years(fetcher, {str(y): available[y] for y in wanted}, data_dir,
                                   frozenset(str(y) for y in refresh), missed)
    finally:
        if refusal:  # the other site was asked, with or without success: now wait
            _record_hold(data_dir, refusal)
    summary: dict[str, object] = {"new_year": new_year} if new_year else {}
    if problem:
        summary["new_year_problem"] = problem
    if index_note:
        summary |= {"index": f"saved list used: {index_note}", "index_problem": "failed"}
    summary |= {
        "years": {i["year"]: i["state"] for i in items},
        "sha256": {i["year"]: i["sha256"] for i in items},
    }
    if missed:
        summary["download_failures"] = missed
    if plan is None:
        summary["import"] = "pending: no import plan given"
        return summary
    result = _import_archives(data_dir, items, plan)
    summary["import"] = result
    kept = _still_failed(failed, items, result["failures"])
    write_atomic(failed_file, json.dumps(kept).encode("utf-8"))
    summary["health"] = _health(data_dir, plan)
    return summary


def _last_line(data_dir: Path) -> str | None:
    path = data_dir / "update_log.jsonl"
    if not path.is_file():
        return None
    lines = path.read_text("utf-8", errors="replace").splitlines()
    return lines[-1] if lines else None


def last_run(data_dir: Path) -> dict[str, str] | None:
    """``{"at", "status"}`` of the latest logged update; None if there is none."""
    line = _last_line(data_dir)
    if line is None:
        return None
    try:
        entry = json.loads(line)
        return {"at": str(entry["at"]), "status": str(entry["status"])}
    except (ValueError, TypeError, KeyError):
        return {"at": "", "status": "unreadable"}


def new_year_problem(data_dir: Path) -> str:
    """What the latest logged update says went wrong with the new year's link; else ""."""
    try:
        word = json.loads(_last_line(data_dir) or "{}")["detail"]["new_year_problem"]
    except (ValueError, TypeError, KeyError):
        return ""
    return word if word in NEW_YEAR_PROBLEMS else ""


def log_run(data_dir: Path, status: str, detail: object) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"at": now_utc(), "status": status, "detail": detail}, ensure_ascii=False)
    path = data_dir / "update_log.jsonl"
    start = "\n" if unfinished_line(path) else ""  # a cut-off line must not swallow this one
    with path.open("a", encoding="utf-8") as out:
        out.write(start + line + "\n")

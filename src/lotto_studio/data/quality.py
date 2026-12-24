"""Data quality (SPEC section 8, D-025): quarantine, single_source, segments.

Every imported row is kept as an *observation*; everything else is derived from
the observations, so a conflict can never be lost or silently resolved.

The draw calendar registry is EMPTY: no official schedule (weekdays, added and
cancelled draws) has been read yet. Every year boundary is therefore unverified.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from .draws import CANONICAL, KEY, DataError, missing_periods

STALE_DAYS = 7
CLAIMED_ORIGIN_NOTE = "來源網址為宣稱值、非平台直接下載"
RIGHTS_NOTE = "授權未完全核實（D-031：僅私人下載、保存、驗證、分析，不得公開散布）"


@dataclass(frozen=True)
class Source:
    """Rights are per use; confirming one never implies the other."""

    official: bool
    analysis_confirmed: bool  # download, keep locally, analyse
    redistribution_confirmed: bool = False  # repository, UI export, deployment
    download_confirmed: bool = False  # Owner confirmation to fetch the files
    basis: str = ""  # evidence and scope of the two flags
    origin: str = ""  # ids with the same origin never corroborate each other
    claimed_origin: bool = False  # handed over by hand, not downloaded by us
    rights_fully_verified: bool = False  # False: reports must say so


# Unregistered source ids count as unofficial with no confirmed rights.
SOURCES: dict[str, Source] = {
    "tlc:72921-linked-zip": Source(
        origin="tlc:72921",
        official=True,
        analysis_confirmed=True,
        redistribution_confirmed=False,
        download_confirmed=True,  # D-031（L-A00 有條件接受 D-029）
        basis=(
            "D-031：有條件接受 D-029，限私人下載、保存、驗證、分析；授權未完全核實，不得公開散布。"
            "依據：國庫署 2026-05-25 於 data.gov.tw/dataset/72921 回覆開獎號碼可供下載應用；"
            "未明寫開放授權適用連結檔。原始檔與逐期衍生資料不得入庫、匯出或部署。"
        ),
    ),
    "tlc:72921-linked-zip:owner_supplied": Source(
        origin="tlc:72921",
        claimed_origin=True,
        official=True,
        analysis_confirmed=True,
        redistribution_confirmed=False,
        download_confirmed=False,
        basis=(
            "Owner 手動提供，非本程式直接下載：來源網址為宣稱值，未經核實。"
            "D-031：限私人保存、驗證、分析；授權未完全核實，不得公開散布。"
            "原始檔與逐期衍生資料不得入庫、匯出或部署。"
        ),
    ),
}


@dataclass(frozen=True)
class ScheduleRule:
    """Regular draw weekdays (Monday=0), verified for every day in the range.

    Verifying a range includes its added and cancelled draws.
    """

    start: date
    end: date
    weekdays: frozenset[int]
    source_url: str
    verified_on: date


@dataclass(frozen=True)
class DrawCalendar:
    version: str
    rules: tuple[ScheduleRule, ...] = ()
    added: frozenset[date] = field(default_factory=frozenset)
    cancelled: frozenset[date] = field(default_factory=frozenset)

    def is_draw_day(self, day: date) -> bool | None:
        """None when no rule, or more than one rule, covers the day."""
        hits = [r for r in self.rules if r.start <= day <= r.end]
        if len(hits) != 1:
            return None
        return day not in self.cancelled and (
            day in self.added or day.weekday() in hits[0].weekdays)

    def adjacent(self, earlier: date, later: date) -> bool | None:
        """True if both are draw days with none in between; None if unverified."""
        if later <= earlier:
            return False
        days = [earlier + timedelta(n) for n in range((later - earlier).days + 1)]
        flags = [self.is_draw_day(d) for d in days]
        if any(f is None for f in flags):
            return None
        return bool(flags[0] and flags[-1] and not any(flags[1:-1]))


CALENDARS: dict[str, DrawCalendar] = {
    "L": DrawCalendar("unverified-0"),
    "P": DrawCalendar("unverified-0"),
}


def union(existing: pd.DataFrame | None, incoming: pd.DataFrame) -> pd.DataFrame:
    """Idempotent observation log: one row per period, content and source."""
    frames = [f for f in (existing, incoming) if f is not None and not f.empty]
    if not frames:
        return incoming.copy()
    joined = pd.concat(frames, ignore_index=True)
    return joined.drop_duplicates([*KEY, "content_sha256", "source_id"], keep="first"
                                  ).sort_values([*KEY, "source_id"], ignore_index=True)


@dataclass(frozen=True)
class Resolved:
    clean: pd.DataFrame  # one row per period, plus source_count / eligible / claimed_only
    quarantine: pd.DataFrame  # every observation of a conflicting period


def resolve(observations: pd.DataFrame,
            sources: dict[str, Source] = SOURCES) -> Resolved:
    """Quarantine conflicting periods and mark which rows may pass G-DATA."""
    if observations["game"].nunique() > 1:
        raise DataError("one game at a time")
    keys = observations["period"]
    conflict = observations.groupby("period")["content_sha256"].transform("nunique") > 1
    rest = observations[~conflict]
    official = rest["source_id"].map(
        lambda s: s in sources and sources[s].official).astype(bool)
    rights = rest["source_id"].map(
        lambda s: s in sources and sources[s].analysis_confirmed).astype(bool)
    # Only sources with confirmed rights count, both as evidence and as backup.
    origin = rest["source_id"].map(lambda s: (sources[s].origin if s in sources else "") or s)
    observed_directly = rest["source_id"].map(
        lambda s: s not in sources or not sources[s].claimed_origin).astype(bool)
    usable = pd.DataFrame({
        "period": keys[~conflict],
        "source": origin.where(rights),
        "official": official & rights,
        "direct": observed_directly & rights,
    }).groupby("period").agg(source_count=("source", "nunique"), official=("official", "any"),
                             direct=("direct", "any"))
    clean = rest.drop_duplicates("period", keep="first").join(usable, on="period")
    clean["eligible"] = (clean["source_count"] >= 2) | clean["official"]
    clean["claimed_only"] = clean["eligible"] & ~clean["direct"]
    return Resolved(
        clean.drop(columns=["official", "direct"]).sort_values("period", ignore_index=True),
        observations.loc[conflict, list(CANONICAL)].reset_index(drop=True))


def integrity_errors(clean: pd.DataFrame) -> list[str]:
    """Cross-row checks: one draw per date and dates increasing with periods."""
    dates = clean["draw_date"].astype("string")
    bad = dates.duplicated(keep=False) | (dates <= dates.shift()).fillna(False).astype(bool)
    return clean.loc[bad, "period"].tolist()


def _follows(previous: tuple[str, str], current: tuple[str, str],
             calendar: DrawCalendar) -> bool:
    """Is ``current`` (period, date) proven to be the draw right after ``previous``?"""
    (p0, d0), (p1, d1) = previous, current
    year0, seq0 = divmod(int(p0), 1_000_000)
    year1, seq1 = divmod(int(p1), 1_000_000)
    if year1 == year0:
        return seq1 == seq0 + 1
    return (year1 == year0 + 1 and seq1 == 1
            and calendar.adjacent(date.fromisoformat(d0), date.fromisoformat(d1)) is True)


def segments(clean: pd.DataFrame, calendar: DrawCalendar) -> list[dict[str, object]]:
    """Maximal runs of eligible, proven-consecutive draws. O(n)."""
    broken = set(integrity_errors(clean))
    runs: list[list[tuple[str, str]]] = []
    previous: tuple[str, str] | None = None
    for period, day, eligible in zip(clean["period"], clean["draw_date"], clean["eligible"]):
        if not eligible or period in broken or not re.fullmatch(r"[0-9]{9}", period):
            previous = None
            continue
        if previous is None or not _follows(previous, (period, day), calendar):
            runs.append([])
        previous = (period, day)
        runs[-1].append(previous)
    return [{"first_period": r[0][0], "last_period": r[-1][0], "first_date": r[0][1],
             "last_date": r[-1][1], "rows": len(r)} for r in runs]


def unverified_boundaries(clean: pd.DataFrame, calendar: DrawCalendar) -> list[int] | None:
    """Years whose end is not proven to connect to the next year's first draw."""
    if clean.empty or missing_periods(clean["period"]) is None:
        return None
    ordered = clean.sort_values("period")
    year = ordered["period"].str[:3]
    last = ordered.groupby(year).tail(1)
    first = ordered.groupby(year).head(1)
    ends = list(zip(last["period"], last["draw_date"]))[:-1]
    starts = list(zip(first["period"], first["draw_date"]))[1:]
    return [int(e[0][:3]) for e, s in zip(ends, starts) if not _follows(e, s, calendar)]


def assess(
    observations: pd.DataFrame,
    today: date | None = None,
    first_period: str | None = None,
    calendar: DrawCalendar | None = None,
    sources: dict[str, Source] = SOURCES,
) -> tuple[Resolved, dict[str, object]]:
    """Health report for one game. ``verified_rows`` is the real-data count."""
    if observations.empty:
        raise DataError("no observations")
    calendar = calendar or CALENDARS[str(observations["game"].iloc[0])]
    resolved = resolve(observations, sources)
    clean = resolved.clean
    today = today or datetime.now(timezone.utc).date()
    latest = clean["draw_date"].max() if not clean.empty else None
    gaps = missing_periods(clean["period"], first_period) if not clean.empty else None
    boundaries = unverified_boundaries(clean, calendar)
    runs = segments(clean, calendar)
    verified = sum(int(r["rows"]) for r in runs)
    errors = integrity_errors(clean)
    flags = {
        "STALE": latest is not None and (today - date.fromisoformat(latest)).days > STALE_DAYS,
        "GAP": bool(gaps),
        "GAP_UNVERIFIED": gaps is None or first_period is None or bool(boundaries),
        "CONFLICT": not resolved.quarantine.empty or bool(errors),
        "BLOCKED": bool((~clean["eligible"]).any()),
    }
    # Counted like verified_rows: only rows inside segments.
    in_segment = pd.Series(False, index=clean.index)
    for run in runs:
        in_segment |= clean["period"].between(run["first_period"], run["last_period"])
    claimed = int((in_segment & clean["claimed_only"]).sum())
    # From every observation: quarantined files are still held under these rights.
    unverified = observations["source_id"].map(
        lambda s: s not in sources or not sources[s].rights_fully_verified).astype(bool)
    notes = [CLAIMED_ORIGIN_NOTE] if claimed else []
    if unverified.any():
        notes.append(RIGHTS_NOTE)
    return resolved, {
        "rows": len(clean),
        "rights_fully_verified": not bool(unverified.any()),
        "owner_supplied_rows": claimed,
        "notes": notes,
        "verified_rows": verified,
        "single_source_rows": int((clean["eligible"] & (clean["source_count"] == 1)).sum()),
        "earliest": clean["draw_date"].min() if not clean.empty else None,
        "latest": latest,
        "missing": gaps,
        "unverified_boundaries": boundaries,
        "calendar_version": calendar.version,
        "segments": runs,
        "quarantined_periods": sorted(resolved.quarantine["period"].unique().tolist()),
        "integrity_errors": errors,
        "missing_extra": int(clean["extra"].isna().sum()),
        "status": [k for k, v in flags.items() if v] or ["OK"],
    }

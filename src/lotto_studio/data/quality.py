"""Data quality (SPEC section 8, D-025): quarantine, single_source, segments.

Every imported row is kept as an *observation*; everything else is derived from
the observations, so a conflict can never be lost or silently resolved.

Year boundaries are joined as far as the draw calendar (schedule.py) and the
D-033 count check allow, or by the weaker, non-official D-052 data-consistency
check. The latter never clears GAP_UNVERIFIED, and everything is derived again on
every run, so a later official calendar re-checks and overrides it.
"""
from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from .draws import CANONICAL, KEY, DataError, missing_periods
from .schedule import (CALENDARS, CORROBORATION, CorroborationRule, DrawCalendar,
                       ScheduleRule)

STALE_DAYS = 7
CLAIMED_ORIGIN_NOTE = "來源網址為宣稱值、非平台直接下載"
RIGHTS_NOTE = "授權未完全核實（D-031：僅私人下載、保存、驗證、分析，不得公開散布）"
CORROBORATION_GRADE = "資料一致性佐證（非官方核實）"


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
            "未明寫開放授權適用連結檔。原始檔與逐期衍生資料不得入庫、匯出或部署；"
            "唯一例外：加密的開獎事實傳至 Owner 私人庫（D-068，有條件）。"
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
            "原始檔與逐期衍生資料不得入庫、匯出或部署；"
            "唯一例外：加密的開獎事實傳至 Owner 私人庫（D-068，有條件）。"
        ),
    ),
    # Daily result page (daily.py). download_confirmed is its switch; cloud transfer
    # is a separate decision (publish.CLOUD_TRANSFER_ALLOWED).
    "ctbc:result-page": Source(
        origin="ctbc",
        official=True,
        analysis_confirmed=True,
        redistribution_confirmed=False,
        download_confirmed=True,
        basis=(
            "發行機構中國信託商業銀行的開獎結果頁（lotto.ctbcbank.com）。L-A07 附條件核證"
            "（#96 留言 8084552090）：只取期別、日期、號碼，限私人保存與分析；沒有明示授權，"
            "依據為開獎事實與未見禁止。原始頁不得入庫、匯出或傳至雲端；開獎事實傳至私人庫另案核准。"
        ),
    ),
}


def union(existing: pd.DataFrame | None, incoming: pd.DataFrame) -> pd.DataFrame:
    """Idempotent observation log: one row per period, content and source."""
    frames = [f for f in (existing, incoming) if f is not None and not f.empty]
    if not frames:
        return incoming.copy()
    joined = pd.concat(frames, ignore_index=True)
    return joined.drop_duplicates([*KEY, "content_sha256", "source_id"], keep="first"
                                  ).sort_values([*KEY, "source_id"], ignore_index=True)


def compare(rows: pd.DataFrame, observations: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Daily rows (daily.py) against the yearly data: (not there yet, contradicted).

    Contradicted: the yearly data hold that period or that date with other content.
    The rest are confirmed. The yearly data are never changed by this.
    """
    touched = rows["period"].isin(observations["period"]) | rows["draw_date"].isin(
        observations["draw_date"])
    same = rows["content_sha256"].isin(observations["content_sha256"])
    return rows[~touched], rows[touched & ~same]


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


def follows(previous: tuple[str, str], current: tuple[str, str],
             calendar: DrawCalendar) -> bool:
    """Is ``current`` (period, date) proven to be the draw right after ``previous``?

    Across years (D-033) the earlier row must also be the year's last scheduled
    draw by both its sequence number and its date.
    """
    (p0, d0), (p1, d1) = previous, current
    year0, seq0 = divmod(int(p0), 1_000_000)
    year1, seq1 = divmod(int(p1), 1_000_000)
    if year1 == year0:
        return seq1 == seq0 + 1
    first, second = date.fromisoformat(d0), date.fromisoformat(d1)
    return (year1 == year0 + 1 and seq1 == 1
            and calendar.year_end(first.year) == (seq0, first)
            and calendar.adjacent(first, second) is True)


def segments(clean: pd.DataFrame, calendar: DrawCalendar,
             corroborated: Collection[int] = ()) -> list[dict[str, object]]:
    """Maximal runs of eligible, proven-consecutive draws. O(n).

    ``corroborated`` (from ``corroborated_boundaries``) are ROC years also joined
    to the next; a run holding such a join lists them under the same key.
    """
    broken = set(integrity_errors(clean))
    runs: list[list[tuple[str, str]]] = []
    joins: list[list[int]] = []  # per run
    previous: tuple[str, str] | None = None
    for period, day, eligible in zip(clean["period"], clean["draw_date"], clean["eligible"]):
        if not eligible or period in broken or not re.fullmatch(r"[0-9]{9}", period):
            previous = None
            continue
        current = (period, day)
        if previous is not None and follows(previous, current, calendar):
            runs[-1].append(current)
        elif (previous is not None and int(previous[0][:3]) in corroborated
                and int(period) // 1_000_000 == int(previous[0][:3]) + 1
                and int(period) % 1_000_000 == 1):
            joins[-1].append(int(previous[0][:3]))
            runs[-1].append(current)
        else:
            runs.append([current])
            joins.append([])
        previous = current
    return [{"first_period": r[0][0], "last_period": r[-1][0], "first_date": r[0][1],
             "last_date": r[-1][1], "rows": len(r)}
            | ({"corroborated_boundaries": j} if j else {}) for r, j in zip(runs, joins)]


def _expected_days(year: int, calendar: DrawCalendar, rule: CorroborationRule) -> list[date]:
    """Draw days of a Gregorian year; an official verdict on a day always wins."""
    first = date(year, 1, 1)
    out = []
    for offset in range((date(year, 12, 31) - first).days + 1):
        day = first + timedelta(offset)
        official = calendar.is_draw_day(day)
        if day.weekday() in rule.weekdays if official is None else official:
            out.append(day)
    return out


def _corroborates(year: int, clean: pd.DataFrame, calendar: DrawCalendar,
                  rule: CorroborationRule, broken: set[str]) -> bool:
    """D-052: does the data agree with itself across ROC ``year`` -> ``year + 1``?

    The earlier year must be complete, the later one a prefix (sequences from 1 on
    the expected days, in order), every row eligible and without integrity errors,
    and at least one announced anchor in the two years, none contradicted.
    """
    anchors = [a for a in rule.anchors if int(a[0]) // 1_000_000 in (year, year + 1)]
    if not anchors:
        return False
    days: dict[int, list[str]] = {}
    have: dict[str, str] = {}
    for y in (year, year + 1):
        part = clean[clean["period"].str[:3].astype(int) == y].sort_values("period")
        if part.empty or not part["eligible"].all() or part["period"].isin(broken).any():
            return False
        days[y] = [d.isoformat() for d in _expected_days(y + 1911, calendar, rule)]
        expected = days[y] if y == year else days[y][:len(part)]
        rows = list(zip(part["period"], part["draw_date"]))
        if rows != [(f"{y * 1_000_000 + s}", d) for s, d in enumerate(expected, 1)]:
            return False
        have.update(rows)
    for period, day, _ in anchors:
        y, seq = divmod(int(period), 1_000_000)
        found = have.get(period)
        if found is None and 0 < seq <= len(days[y]):
            found = days[y][seq - 1]
        if found != day.isoformat():
            return False
    return True


def corroborated_boundaries(clean: pd.DataFrame, calendar: DrawCalendar,
                            rule: CorroborationRule | None) -> list[int]:
    """The ``unverified_boundaries`` that pass the D-052 data-consistency check."""
    unverified = unverified_boundaries(clean, calendar)
    if rule is None or not unverified:
        return []
    broken = set(integrity_errors(clean))
    return [y for y in unverified if _corroborates(y, clean, calendar, rule, broken)]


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
    return [int(e[0][:3]) for e, s in zip(ends, starts) if not follows(e, s, calendar)]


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
    game = str(observations["game"].iloc[0])
    calendar = calendar or CALENDARS[game]
    resolved = resolve(observations, sources)
    clean = resolved.clean
    today = today or datetime.now(timezone.utc).date()
    latest = clean["draw_date"].max() if not clean.empty else None
    gaps = missing_periods(clean["period"], first_period) if not clean.empty else None
    boundaries = unverified_boundaries(clean, calendar)
    corroborated = corroborated_boundaries(clean, calendar, CORROBORATION.get(game))
    runs = segments(clean, calendar, corroborated)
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
    if corroborated:
        years = "、".join(str(y) for y in corroborated)
        notes.append(f"民國 {years} 年底與次年之間的跨年邊界以{CORROBORATION_GRADE}接合；"
                     "未取得官方完整開獎日程驗證，取得官方公告後重新核對。")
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
        "corroborated_boundaries": corroborated,
        "calendar_version": calendar.version,
        "segments": runs,
        "quarantined_periods": sorted(resolved.quarantine["period"].unique().tolist()),
        "integrity_errors": errors,
        "missing_extra": int(clean["extra"].isna().sum()),
        "status": [k for k, v in flags.items() if v] or ["OK"],
    }

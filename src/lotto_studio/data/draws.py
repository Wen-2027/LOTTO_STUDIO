"""Canonical draw table (SPEC section 8): validation, merge, gaps, health.

The layout of the official draw files is unverified, so there is no default
column mapping: the caller supplies one after reading a real authorised file.
Missing values stay missing; any invalid row rejects the whole import.
"""
from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Game:
    code: str
    pool: int
    extra_pool: int
    extra_distinct: bool  # special number is drawn from the same drum as main


GAMES: dict[str, Game] = {"L": Game("L", 49, 49, True), "P": Game("P", 38, 8, False)}
MAIN: tuple[str, ...] = ("m1", "m2", "m3", "m4", "m5", "m6")
KEY: tuple[str, ...] = ("game", "period")
CONTENT: tuple[str, ...] = ("game", "period", "draw_date", *MAIN, "extra")
CANONICAL: tuple[str, ...] = (*CONTENT, "source_id", "retrieved_at", "content_sha256")
STALE_DAYS = 7


class DataError(ValueError):
    """Input rejected; nothing should be written."""


def read_csv(raw: bytes) -> pd.DataFrame:
    """Read a UTF-8 CSV as strings, keeping empty cells as empty strings."""
    try:
        return pd.read_csv(io.BytesIO(raw), dtype="string", encoding="utf-8-sig",
                           keep_default_na=False)
    except (UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise DataError(f"not a readable UTF-8 CSV: {exc}") from exc


def _integers(column: pd.Series) -> pd.Series:
    text = column.astype("string").str.strip()
    return pd.to_numeric(text.where(text.str.fullmatch(r"\d{1,2}", na=False)),
                         errors="coerce").astype("Int64")


def _dates(column: pd.Series, date_format: str) -> pd.Series:
    text = column.astype("string").str.strip()
    if date_format == "ROC":  # YYY/MM/DD in Minguo years
        parts = text.str.extract(r"^(\d{2,3})/(\d{1,2})/(\d{1,2})$")
        year = pd.to_numeric(parts[0], errors="coerce") + 1911
        text = (year.astype("Int64").astype("string") + "/" + parts[1] + "/" + parts[2])
        date_format = "%Y/%m/%d"
    return pd.to_datetime(text, format=date_format, errors="coerce")


def normalise(
    frame: pd.DataFrame,
    game: str,
    mapping: dict[str, str],
    date_format: str,
    source_id: str,
    retrieved_at: str,
) -> pd.DataFrame:
    """Map a source table to the canonical schema and validate it (vectorised).

    ``mapping`` is canonical name -> source column for period, draw_date,
    m1..m6 and extra.
    """
    if game not in GAMES:
        raise DataError(f"unknown game {game!r}")
    spec = GAMES[game]
    required = ("period", "draw_date", *MAIN, "extra")
    unmapped = [k for k in required if k not in mapping]
    absent = [v for v in mapping.values() if v not in frame.columns]
    if unmapped or absent:
        raise DataError(f"mapping incomplete: unmapped={unmapped} absent_columns={absent}")
    if frame.empty:
        raise DataError("no rows")
    frame = frame.reset_index(drop=True)

    out = pd.DataFrame(index=frame.index)
    out["game"] = pd.Series(game, index=frame.index, dtype="string")
    out["period"] = frame[mapping["period"]].astype("string").str.strip()
    dates = _dates(frame[mapping["draw_date"]], date_format)
    main = pd.concat([_integers(frame[mapping[m]]) for m in MAIN], axis=1, keys=MAIN)
    extra_text = frame[mapping["extra"]].astype("string").str.strip().fillna("")
    extra = _integers(extra_text)

    values = np.sort(main.fillna(0).to_numpy(dtype=np.int64), axis=1)
    problems = {
        "period empty": out["period"].fillna("") == "",
        "period duplicated": out["period"].duplicated(keep=False),
        "date invalid": dates.isna(),
        "date in the future": dates > pd.Timestamp(date.today()),
        "main missing or out of range": pd.Series(
            (values[:, 0] < 1) | (values[:, -1] > spec.pool), index=frame.index),
        "main repeated": pd.Series((np.diff(values, axis=1) == 0).any(axis=1), index=frame.index),
        "extra invalid": (extra_text != "") & (~extra.between(1, spec.extra_pool).fillna(False)),
    }
    if spec.extra_distinct:
        hit = (values == extra.fillna(0).to_numpy(dtype=np.int64)[:, None]).any(axis=1)
        problems["extra repeats a main number"] = pd.Series(hit, index=frame.index)
    report = [f"{name}: rows {list(mask[mask.fillna(True)].index[:10])}"
              for name, mask in problems.items() if mask.fillna(True).any()]
    if report:
        raise DataError("; ".join(report))

    out["draw_date"] = dates.dt.strftime("%Y-%m-%d").astype("string")
    out[list(MAIN)] = pd.DataFrame(values, columns=list(MAIN), index=frame.index).astype("Int64")
    out["extra"] = extra
    out["source_id"] = pd.Series(source_id, index=frame.index, dtype="string")
    out["retrieved_at"] = pd.Series(retrieved_at, index=frame.index, dtype="string")
    out["content_sha256"] = _row_hashes(out)
    return out[list(CANONICAL)].sort_values(list(KEY), ignore_index=True)


def _row_hashes(frame: pd.DataFrame) -> pd.Series:
    """SHA-256 of ``game,period,date,m1..m6,extra\\n``; a missing extra is empty."""
    text = frame[list(CONTENT)].astype("string").fillna("")
    lines = text.iloc[:, 0].str.cat(text.iloc[:, 1:], sep=",") + "\n"
    return lines.map(lambda s: hashlib.sha256(s.encode()).hexdigest()).astype("string")


def merge(existing: pd.DataFrame | None, incoming: pd.DataFrame) -> pd.DataFrame:
    """Idempotent incremental merge; differing content for a period is a CONFLICT."""
    if existing is None or existing.empty:
        return incoming.sort_values(list(KEY), ignore_index=True)
    both = existing.merge(incoming, on=list(KEY), suffixes=("_old", "_new"))
    clash = both[both["content_sha256_old"] != both["content_sha256_new"]]
    if not clash.empty:
        raise DataError(f"CONFLICT in periods {clash['period'].tolist()[:20]}")
    joined = pd.concat([existing, incoming], ignore_index=True)
    return joined.drop_duplicates(list(KEY), keep="first").sort_values(
        list(KEY), ignore_index=True)


def load_canonical(raw: bytes) -> pd.DataFrame:
    """Reload a canonical CSV and verify every row hash."""
    frame = read_csv(raw)
    if list(frame.columns) != list(CANONICAL):
        raise DataError("canonical file has unexpected columns")
    for name in (*MAIN, "extra"):
        frame[name] = pd.to_numeric(frame[name].replace("", pd.NA)).astype("Int64")
    if not (_row_hashes(frame) == frame["content_sha256"]).all():
        raise DataError("canonical file fails its row hashes")
    return frame


def missing_periods(periods: pd.Series, first_period: str | None = None) -> list[str] | None:
    """Gaps per year, assuming periods are ``YYY`` + 6-digit sequence.

    ``first_period`` is the game's launch period, supplied by the caller from an
    authoritative source. Without it, anything before the earliest row is unknown
    and is not reported (``health`` then says GAP_UNVERIFIED). Returns None when
    the period format does not match. Draws missing after the last row of any
    year cannot be detected from sequence numbers.
    """
    if first_period is not None and not re.fullmatch(r"[0-9]{3}(?!000000)[0-9]{6}", first_period):
        raise DataError(f"first_period must be 9 digits with sequence >= 1: {first_period!r}")
    text = periods.astype("string")
    if text.empty or not text.str.fullmatch(r"\d{9}", na=False).all():
        return None
    numbers = np.unique(text.astype("int64").to_numpy())
    years, seqs = numbers // 1_000_000, numbers % 1_000_000
    if first_period is None:
        first_year, first_seq = int(years[0]), int(seqs[0])
    else:
        if numbers[0] < int(first_period):
            raise DataError(f"period {numbers[0]} is earlier than first_period {first_period}")
        first_year, first_seq = divmod(int(first_period), 1_000_000)
    gaps: list[str] = []
    for year in range(first_year, int(years[-1]) + 1):
        have = seqs[years == year]
        if have.size == 0:
            gaps.append(f"{year}: whole year")
            continue
        start = first_seq if year == first_year else 1
        lost = np.setdiff1d(np.arange(start, have.max() + 1), have)
        gaps.extend(f"{year * 1_000_000 + int(s)}" for s in lost)
    return gaps


def health(
    frame: pd.DataFrame, today: date | None = None, first_period: str | None = None
) -> dict[str, object]:
    """Summary for one game. CONFLICT is raised by merge; BLOCKED is a rights state.

    A single source cannot show that draws are missing after the last row of a
    year, so every earlier year is listed in ``unverified_year_ends`` and the
    status carries GAP_UNVERIFIED. Comparing with a second source (not
    implemented) is needed to clear it. For the latest year only STALE applies,
    so a draw missing for up to STALE_DAYS days is not noticed.
    """
    if frame.empty:
        return {"rows": 0, "earliest": None, "latest": None, "status": [], "missing": None,
                "unverified_year_ends": None}
    today = today or datetime.now(timezone.utc).date()
    latest = date.fromisoformat(frame["draw_date"].max())
    gaps = missing_periods(frame["period"], first_period)
    status = (["STALE"] if (today - latest).days > STALE_DAYS else []) + (["GAP"] if gaps else [])
    year_ends = None
    if gaps is not None:
        years = np.unique(frame["period"].astype("int64").to_numpy() // 1_000_000)
        year_ends = [int(y) for y in years[:-1]]
    if gaps is None or first_period is None or year_ends:
        status.append("GAP_UNVERIFIED")
    return {
        "rows": len(frame),
        "earliest": frame["draw_date"].min(),
        "latest": latest.isoformat(),
        "missing": gaps,
        "unverified_year_ends": year_ends,
        "missing_extra": int(frame["extra"].isna().sum()),
        "status": status or ["OK"],
    }

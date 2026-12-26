"""The newest draw of each game from the issuer's own result page (T-31).

The page holds only the latest period, so it never replaces the yearly files: rows
are kept in ``daily/`` and wait there for the yearly file to confirm them. Only rows
that directly continue the yearly data may be calculated with (``extend``); a row the
yearly file contradicts is set aside and reported (``mismatched``), the yearly data stay.

Conditions of use (L-A07, https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8084552090):
one read per draw, after it is due, and at most three repeats, at least MIN_WAIT apart
(READ_HOURS; a page without the draw counts as a failed read);
robots.txt first; only period, date and numbers are taken. A refusal, a rate limit, a
challenge, wording about rights or automated reading, or a page that is not exactly as
expected writes STOP_FILE: nothing is requested again until a person removes it with
``data_cli.py daily-resume``.
"""
from __future__ import annotations

import email.utils
import html
import json
import math
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import partial
from pathlib import Path

import pandas as pd

from . import draws, quality, routine
from .download import MAX_CRAWL_DELAY, robots_rules
from .due import FRESH, awaiting_dates, due_at, overdue, stored_dates
from .fetch import DAILY_HOST, DAILY_URL, AccessDenied, FetchError, Fetcher
from .schedule import CALENDARS
from .store import now_utc, recorded, save_raw, write_atomic

SOURCE_ID = "ctbc:result-page"
LOG_FILE = "daily_log.jsonl"
STOP_FILE = "daily_stop.json"
# Hours after a draw falls due: 00:30, 01:45, 07:30 and 13:00 with the fixed schedule.
# When the page is updated is not known; it was seen to change around noon the next day
# (2026-12-26), so the reads are spread out. The second leaves the first time to finish.
READ_HOURS = (0.0, 1.25, 7.0, 12.5)
MIN_WAIT = timedelta(minutes=60)
NAMES = {"L": "大樂透", "P": "威力彩"}
# Not on the page when it was read for the audit (2026-12-26). Any of them: stop.
_WORDING = re.compile(
    r"條款|著作權|版權|copyright|禁止|轉載|重製|爬蟲|機器人|robot|noindex|captcha|驗證碼"
    r"|自動(?:化|讀取|擷取|下載|程式|查詢)|requestrejected|accessdenied|supportid")
_HEADER = r"遊 ?戲 {} 期 ?別 "
_ROW = (r"第 (?P<period>\d{{9}}) 期 開獎日期 民國 (?P<y>\d{{3}}) 年 (?P<m>\d{{1,2}}) 月 "
        r"(?P<d>\d{{1,2}}) 日 兌獎期限 至 \d{{3}} 年 \d{{1,2}} 月 \d{{1,2}} 日 (?:\(註\d\) )?"
        r"本期中獎號碼 {0}依大小順序排列： (?P<sorted>(?:\d\d ){{6}}){1}： (?P<extra>\d\d) "
        r"{0}依開出順序排列： (?P<drawn>(?:\d\d ){{6}})(?!\d)")
_ROWS = {"L": _ROW.format("", "特別號"), "P": _ROW.format("第1區", "第2區")}


class PageError(ValueError):
    """The page is not what was expected. Messages name the check, never a number."""


@dataclass(frozen=True)
class Row:
    period: str
    day: date
    main: tuple[int, ...]
    extra: int


def enabled() -> bool:
    return quality.SOURCES[SOURCE_ID].download_confirmed


def check_wording(raw: bytes) -> None:
    text = unicodedata.normalize("NFKC", raw.decode("utf-8", errors="replace")).lower()
    for part in (text, re.sub(r"<[^>]*>", "", html.unescape(text))):
        if found := _WORDING.search(re.sub(r"\s+", "", part)):
            raise PageError(f"wording that needs a person: {found[0]!r}")


def parse_page(raw: bytes) -> dict[str, Row]:
    """Both games or PageError. Prizes, shops and other games are not looked at."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise PageError("the page is not UTF-8") from exc
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)  # holds old and unused panels
    text = " ".join(html.unescape(re.sub(r"<[^>]*>", " ", text)).split())
    out = {}
    for game, name in NAMES.items():
        starts = [m.end() for m in re.finditer(_HEADER.format(name), text)]
        if len(starts) != 1:
            raise PageError(f"{game}: {len(starts)} result tables instead of one")
        found = re.compile(_ROWS[game], re.ASCII).match(text, starts[0])
        if not found:
            raise PageError(f"{game}: the result table has another structure")
        ordered, drawn = (tuple(map(int, found[key].split())) for key in ("sorted", "drawn"))
        if ordered != tuple(sorted(drawn)):
            raise PageError(f"{game}: the two listings of the numbers differ")
        try:
            day = date(int(found["y"]) + 1911, int(found["m"]), int(found["d"]))
        except ValueError as exc:
            raise PageError(f"{game}: not a date") from exc
        out[game] = Row(found["period"], day, ordered, int(found["extra"]))
    return out


def load(data_dir: Path, game: str) -> pd.DataFrame | None:
    path = data_dir / "daily" / f"draws_{game}.csv"
    return draws.load_canonical(path.read_bytes()) if path.is_file() else None


def _known(data_dir: Path, game: str) -> pd.DataFrame:
    """Yearly rows, and the daily rows they do not contradict."""
    path, rows = data_dir / "canonical" / f"draws_{game}.csv", []
    if path.is_file():
        rows.append(draws.load_canonical(path.read_bytes()))
    daily = load(data_dir, game)
    if daily is not None:
        rows.append(daily[~daily["period"].isin(mismatched(data_dir, game))])
    rows = [f for f in rows if not f.empty]
    if not rows:
        raise ValueError(f"{game}: no yearly data yet to check the page against")
    return pd.concat(rows, ignore_index=True)


def _checked(row: Row, game: str, known: pd.DataFrame, changes: routine.Exceptions,
             now: datetime, draw_time: str) -> pd.DataFrame:
    """The row in canonical form, if date, period and numbers fit what is stored."""
    record = {"period": row.period, "draw_date": row.day.isoformat(), "extra": str(row.extra),
              **{name: str(n) for name, n in zip(draws.MAIN, row.main)}}
    try:
        frame = draws.normalise(pd.DataFrame([record], dtype="string"), game,
                                {name: name for name in record}, "%Y-%m-%d", SOURCE_ID, now_utc())
    except draws.DataError as exc:
        raise PageError(f"{game}: {exc}") from exc
    same = known[(known["period"] == row.period) | (known["draw_date"] == record["draw_date"])]
    if len(same):
        if set(same["content_sha256"]) != set(frame["content_sha256"]):
            raise PageError(f"{game}: differs from the stored draw of that period or date")
        return frame
    expects = partial(routine.expects_draw, game, CALENDARS[game], changes=changes)
    newest = known.loc[known["draw_date"].astype(str).idxmax()]
    last = date.fromisoformat(newest["draw_date"])
    if row.day < last:
        raise PageError(f"{game}: older than the stored data, but not in it")
    if not expects(row.day) or due_at(row.day, draw_time, 0) > now:
        raise PageError(f"{game}: the date is not one of a finished draw")
    # The period must be the one the schedule leads to, counted from the newest stored draw.
    first, number = last + timedelta(days=1), int(newest["period"]) % 1_000_000
    if row.day.year != last.year:
        first, number = date(row.day.year, 1, 1), 0
    number += sum(expects(first + timedelta(n)) for n in range((row.day - first).days + 1))
    if row.period != f"{row.day.year - 1911:03d}{number:06d}":
        raise PageError(f"{game}: the period does not follow from the draw schedule")
    return frame


def read_log(data_dir: Path) -> list[dict[str, object]]:
    try:
        lines = (data_dir / LOG_FILE).read_text("utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return []
    out = []
    for line in lines:
        try:
            entry = json.loads(line)
            datetime.fromisoformat(entry["at"])
            out.append(entry | {"status": str(entry["status"])})
        except (ValueError, TypeError, KeyError):
            continue
    return out


def log(data_dir: Path, status: str, **details: object) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    entry = {"at": now_utc(), "status": status, "host": DAILY_HOST, **details}
    with (data_dir / LOG_FILE).open("a", encoding="utf-8") as out:
        out.write(json.dumps(entry, ensure_ascii=False) + "\n")


def wanted(data_dir: Path, now: datetime, draw_time: str, delay_hours: float) -> dict[str, date]:
    """Games whose newest draw fell due within the last day and is held nowhere yet."""
    changes, out = routine.load_exceptions(data_dir), {}
    for game, calendar in CALENDARS.items():
        have = {*stored_dates(data_dir, game), *awaiting_dates(data_dir, game)}
        due = overdue(calendar, have, now, draw_time, delay_hours, expects=partial(
            routine.expects_draw, game, calendar, changes=changes[game]))
        if have and due.overdue and due_at(due.overdue[-1], draw_time, delay_hours) > now - FRESH:
            out[game] = due.overdue[-1]
    return out


def next_read(data_dir: Path, days: Mapping[str, date], draw_time: str,
              delay_hours: float) -> datetime | None:
    """The earliest time the page may be read for ``days``; None if not again."""
    if not enabled() or not days or (data_dir / STOP_FILE).exists():
        return None
    since = min(due_at(day, draw_time, delay_hours) for day in days.values())
    tries = [e for e in read_log(data_dir)
             if "for" in e and datetime.fromisoformat(str(e["at"])) >= since]
    if len(tries) >= len(READ_HOURS):
        return None
    earliest = since + timedelta(hours=READ_HOURS[len(tries)])
    if tries:
        last = datetime.fromisoformat(str(tries[-1]["at"]))
        asked = datetime.fromtimestamp(float(str(tries[-1].get("until", 0))), timezone.utc)
        earliest = max(earliest, last + MIN_WAIT, asked)
    return earliest


def may_read(data_dir: Path, now: datetime, draw_time: str, delay_hours: float) -> bool:
    earliest = next_read(data_dir, wanted(data_dir, now, draw_time, delay_hours), draw_time,
                         delay_hours)
    return earliest is not None and earliest <= now


def _stop(data_dir: Path, reason: str) -> None:
    write_atomic(data_dir / STOP_FILE, json.dumps(
        {"at": now_utc(), "reason": reason}, ensure_ascii=False).encode("utf-8"))


def resume(data_dir: Path) -> bool:
    """A person has looked at the reason and allows requests again."""
    if not (data_dir / STOP_FILE).exists():
        return False
    log(data_dir, "resumed")
    (data_dir / STOP_FILE).unlink()
    return True


def _utc(header: str | None) -> str | None:
    """A Last-Modified header as a UTC time; None if there is none or it is unreadable."""
    try:
        when = email.utils.parsedate_to_datetime(header or "")
        return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError, OverflowError):
        return None


def _fetch(fetcher: Fetcher) -> bytes:
    rules = robots_rules(fetcher, DAILY_URL)
    if rules.crawl_delay > MAX_CRAWL_DELAY or not rules.can_fetch(DAILY_URL):
        raise AccessDenied(f"robots.txt of {DAILY_HOST} disallows the page or asks for "
                           "too long a delay")
    fetcher.min_interval = max(fetcher.min_interval, rules.crawl_delay)
    return fetcher.get(DAILY_URL)


def run(fetcher: Fetcher, data_dir: Path, now: datetime, draw_time: str = routine.DRAW_TIME,
        delay_hours: float = routine.DELAY_HOURS) -> dict[str, object]:
    """At most one read. ``status``: idle, ok, not_updated or failed (READ_HOURS), stopped."""
    days = wanted(data_dir, now, draw_time, delay_hours)
    earliest = next_read(data_dir, days, draw_time, delay_hours)
    if earliest is None or earliest > now:
        return {"status": "idle", "stored": []}
    changes = routine.load_exceptions(data_dir)
    known = {game: _known(data_dir, game) for game in NAMES}
    asked: dict[str, object] = {"for": {game: day.isoformat() for game, day in days.items()}}
    stored: list[str] = []
    try:
        raw = _fetch(fetcher)
        asked["page_modified"] = _utc(fetcher.last_modified)  # to learn when it is updated
        check_wording(raw)
        if not recorded(data_dir, raw, SOURCE_ID, DAILY_URL):
            save_raw(data_dir, raw, SOURCE_ID, DAILY_URL)
        rows = parse_page(raw)
        frames = {game: _checked(row, game, known[game], changes[game], now, draw_time)
                  for game, row in rows.items()}
    except OSError:
        raise
    except Exception as exc:
        retry_after = exc.retry_after if isinstance(exc, FetchError) else None
        refused = not isinstance(exc, FetchError) or isinstance(exc, AccessDenied) or (
            exc.status is not None and 400 <= exc.status < 500) or retry_after == math.inf
        # Only our own messages are kept; another error could quote the page.
        own = isinstance(exc, (FetchError, PageError))
        reason = str(exc) if own else f"unexpected {type(exc).__name__}"
        if refused:
            _stop(data_dir, reason)
        elif retry_after is not None:
            asked["until"] = now.timestamp() + retry_after
        status = "stopped" if refused else "failed"
        log(data_dir, status, detail=reason, **asked)
        return {"status": status, "stored": stored, "detail": reason}
    for game, frame in frames.items():
        if frame["period"].iloc[0] not in set(known[game]["period"]):
            table = quality.union(load(data_dir, game), frame)
            write_atomic(data_dir / "daily" / f"draws_{game}.csv",
                         table.to_csv(index=False).encode("utf-8"))
            stored.append(game)
    late = [game for game, day in days.items() if rows[game].day < day]
    status = "not_updated" if late else "ok"
    log(data_dir, status, stored=stored, **asked)
    return {"status": status, "stored": stored}


def mismatched(data_dir: Path, game: str) -> list[str]:
    """Periods of the daily rows the yearly data contradict. Those rows are set aside:
    they stay in ``daily/`` and nothing uses them; the yearly data are used as before."""
    path, rows = data_dir / "observations" / f"draws_{game}.csv", load(data_dir, game)
    if rows is None or not path.is_file():
        return []
    return list(quality.compare(rows, draws.load_canonical(path.read_bytes()))[1]["period"])


def extend(observations: pd.DataFrame, rows: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(observations plus the rows that directly continue them, all unconfirmed rows)."""
    waiting = quality.compare(rows, observations)[0].sort_values("period")
    if waiting.empty:
        return observations, waiting
    game = str(observations["game"].iloc[0])
    runs = quality.assess(observations)[1]["segments"]
    if not runs or runs[-1]["last_period"] != observations["period"].max():
        return observations, waiting
    last, take = (runs[-1]["last_period"], runs[-1]["last_date"]), 0
    for current in zip(waiting["period"], waiting["draw_date"]):
        if not quality.follows(last, current, CALENDARS[game]):
            break
        last, take = current, take + 1
    return quality.union(observations, waiting.head(take)), waiting

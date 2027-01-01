"""The newest draw of each game from the issuer's own result page (T-31).

The page holds only the latest period, so it never replaces the yearly files: rows
are kept in ``daily/`` and wait there for the yearly file to confirm them. Only rows
that directly continue the yearly data may be calculated with (``extend``); a row the
yearly file contradicts is set aside and reported (``mismatched``), the yearly data stay.

Conditions of use (L-A07, https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8084552090):
one read per draw, after it is due, and at most three repeats, at least MIN_WAIT apart
(READ_HOURS; a page without the draw counts as a failed read). A draw stays wanted while
the page may still show it, that is until the next draw of its game is held, so a read
that was missed is made at a later wake; the count is per draw and does not start again;
robots.txt first; only period, date and numbers are taken. A refusal, a rate limit, a
challenge, wording about rights or automated reading, or a page that is not exactly as
expected writes STOP_FILE and a "stopped" log entry; either is enough: nothing is
requested again until a person runs ``data_cli.py daily-resume``. Every read is logged
before the request, and there is none if that fails.
"""
from __future__ import annotations

import contextlib
import email.utils
import html
import json
import math
import os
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
from .due import TAIPEI, awaiting_dates, check, due_at, stored_dates
from .fetch import DAILY_HOST, DAILY_URL, AccessDenied, FetchError, Fetcher
from .schedule import CALENDARS
from .readview import ReadView, parsed
from .store import MAX_DAILY, now_utc, recorded, save_raw, write_atomic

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
    r"條款|著作|版權|copyright|©|rightsreserved|智慧財產|侵權|未經|授權|禁止|轉載|轉貼|引用"
    r"|複製|重製|爬蟲|機器人|robot|noindex|captcha|驗證碼"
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
    text = html.unescape(raw.decode("utf-8", errors="replace"))
    text = unicodedata.normalize("NFKC", re.sub("[ⓒⒸ]", "©", text)).lower()  # else a "c"
    for part in (text, re.sub(r"<[^>]*>", "", text)):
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


def check_rows(content: bytes, game: str) -> tuple[pd.DataFrame | None, str]:
    """(rows, "") of a daily file; (None, "size", "unreadable" or "source") if it is unfit."""
    if len(content) > MAX_DAILY:
        return None, "size"
    try:
        rows = draws.load_canonical(content)
        fit = ({date.fromisoformat(day).isoformat() for day in rows["draw_date"]}
               == set(rows["draw_date"]) and set(rows["game"]) <= {game}
               and rows["period"].str.fullmatch(r"[0-9]{9}").all()
               and rows["period"].is_unique and rows["draw_date"].is_unique)
    except (ValueError, TypeError, OverflowError):
        fit = False
    if not fit:
        return None, "unreadable"
    return (rows, "") if set(rows["source_id"]) <= {SOURCE_ID} else (None, "source")


def read(data_dir: Path, game: str) -> tuple[pd.DataFrame | None, str]:
    """(stored rows, why they are not used), for every use but adding a row: these go on
    without an unfit file. Nothing, without a reason, if there is no file or the source
    is switched off (a holder of rights objects: README)."""
    if not enabled():
        return None, ""
    try:
        with (data_dir / "daily" / f"draws_{game}.csv").open("rb") as handle:
            return check_rows(handle.read(MAX_DAILY + 1), game)
    except FileNotFoundError:
        return None, ""
    except OSError:
        return None, "unreadable"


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


def _moment(until: object) -> datetime:
    return datetime.fromtimestamp(float(str(until)), timezone.utc)


def read_log(data_dir: Path) -> list[dict[str, object]]:
    try:
        text = (data_dir / LOG_FILE).read_text("utf-8", errors="replace")
    except FileNotFoundError:
        return []
    return parsed(text, _entries)


def _entries(text: str) -> list[dict[str, object]]:
    out = []
    for line in text.splitlines():
        try:
            entry = json.loads(line)
            at = datetime.fromisoformat(entry["at"])
            if at.tzinfo is None:
                entry["at"] = at.replace(tzinfo=timezone.utc).isoformat()
            _moment(entry.get("until", 0))
            out.append(entry | {"status": str(entry["status"])})
        except (ValueError, TypeError, KeyError, OverflowError, OSError):
            continue
    return out


def log(data_dir: Path, status: str, **details: object) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    entry = {"at": now_utc(), "status": status, "host": DAILY_HOST, **details}
    with (data_dir / LOG_FILE).open("ab+") as out:
        if out.tell():
            out.seek(-1, os.SEEK_END)
            if out.read(1) != b"\n":  # a line that was cut off must not swallow this one
                out.write(b"\n")
        out.write((json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8"))
        out.flush()
        os.fsync(out.fileno())


def halted(data_dir: Path) -> str:
    """"stopped" until a person resumes, by the file or the log; "unreadable" if neither
    can be told (then nothing is requested either); else ""."""
    if not enabled():
        return ""
    try:
        if (data_dir / STOP_FILE).exists():
            return "stopped"
        last = [e["status"] for e in read_log(data_dir) if e["status"] in ("stopped", "resumed")]
    except OSError:
        return "unreadable"
    return "stopped" if last[-1:] == ["stopped"] else ""


def on_page(game: str, day: date, now: datetime, changes: routine.Exceptions,
            draw_time: str) -> bool:
    """Whether the page may still show the draw of ``day``: no later draw of the game has
    been held since (the page holds the newest one only)."""
    today = now.astimezone(TAIPEI).date()
    return not any(
        routine.expects_draw(game, CALENDARS[game], later, changes)
        and due_at(later, draw_time, 0) <= now
        for later in (day + timedelta(n) for n in range(1, (today - day).days + 1)))


def wanted(data_dir: Path, now: datetime, draw_time: str, delay_hours: float) -> dict[str, date]:
    """Games whose newest due draw is held nowhere yet and may still be on the page."""
    changes, out = routine.load_exceptions(data_dir), {}
    for game in CALENDARS:
        due = check(game, stored_dates(data_dir, game), awaiting_dates(data_dir, game), now,
                    changes[game], draw_time, delay_hours)
        if not due.no_data and due.overdue and on_page(
                game, due.overdue[-1], now, changes[game], draw_time):
            out[game] = due.overdue[-1]
    return out


def next_read(data_dir: Path, days: Mapping[str, date], draw_time: str,
              delay_hours: float) -> datetime | None:
    """The earliest time the page may be read for ``days``; None if not again. A log
    that cannot be read is an OSError: no count, no read."""
    if not enabled() or not days:
        return None
    if not isinstance(data_dir, ReadView):  # halted() below then reads the same log (T-285)
        data_dir = ReadView(data_dir)
    entries = read_log(data_dir)
    if halted(data_dir):
        return None
    times = []
    for game, day in days.items():  # counted per draw: one game's reads are not the other's
        tries = sum(isinstance(e.get("for"), dict) and e["for"].get(game) == day.isoformat()
                    for e in entries)
        if tries < len(READ_HOURS):
            times.append(due_at(day, draw_time, delay_hours)
                         + timedelta(hours=READ_HOURS[tries]))
    if not times:
        return None
    earliest = min(times)
    reads = [e for e in entries if e["status"] != "resumed"]
    if reads and datetime.fromisoformat(str(reads[-1]["at"])) >= earliest - MIN_WAIT:
        # counted from the end of the last read, whichever draw it was for
        earliest = datetime.fromisoformat(str(reads[-1]["at"])) + MIN_WAIT
    # what the server asked for holds for later draws too
    return max([earliest, *(_moment(e["until"]) for e in entries if "until" in e)])


def may_read(data_dir: Path, now: datetime, draw_time: str, delay_hours: float) -> bool:
    earliest = next_read(data_dir, wanted(data_dir, now, draw_time, delay_hours), draw_time,
                         delay_hours)
    return earliest is not None and earliest <= now


def _stop(data_dir: Path, reason: str) -> None:
    write_atomic(data_dir / STOP_FILE, json.dumps(
        {"at": now_utc(), "reason": reason}, ensure_ascii=False).encode("utf-8"))


def resume(data_dir: Path) -> bool:
    """A person has looked at the reason and allows requests again."""
    if halted(data_dir) != "stopped":
        return False
    log(data_dir, "resumed")
    (data_dir / STOP_FILE).unlink(missing_ok=True)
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
    log(data_dir, "started", **{"for": {game: day.isoformat() for game, day in days.items()}})
    asked: dict[str, object] = {}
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
        for game, frame in frames.items():
            if frame["period"].iloc[0] not in set(known[game]["period"]):
                table = quality.union(load(data_dir, game), frame)
                write_atomic(data_dir / "daily" / f"draws_{game}.csv",
                             table.to_csv(index=False).encode("utf-8"))
                stored.append(game)
    except OSError as exc:  # of this machine; those of the network are a FetchError
        reason = f"could not be stored: {exc.strerror or type(exc).__name__}"
        log(data_dir, "failed", detail=reason, stored=stored, **asked)
        return {"status": "failed", "stored": stored, "detail": reason}
    except Exception as exc:
        retry_after = exc.retry_after if isinstance(exc, FetchError) else None
        refused = not isinstance(exc, FetchError) or isinstance(exc, AccessDenied) or (
            exc.status is not None and 300 <= exc.status < 500) or retry_after == math.inf
        # Only our own messages are kept; another error could quote the page.
        own = isinstance(exc, (FetchError, PageError))
        reason = str(exc) if own else f"unexpected {type(exc).__name__}"
        if retry_after is not None and retry_after != math.inf:
            asked["until"] = now.timestamp() + min(retry_after, 1e9)
        if refused:
            with contextlib.suppress(OSError):  # the log entry alone holds as well
                _stop(data_dir, reason)
        status = "stopped" if refused else "failed"
        log(data_dir, status, detail=reason, **asked)
        return {"status": status, "stored": stored, "detail": reason}
    late = [game for game, day in days.items() if rows[game].day < day]
    status = "not_updated" if late else "ok"
    log(data_dir, status, stored=stored, **asked)
    return {"status": status, "stored": stored}


def mismatched(data_dir: Path, game: str) -> list[str]:
    """Periods of the daily rows the yearly data contradict. Those rows are set aside:
    they stay in ``daily/`` and nothing uses them; the yearly data are used as before."""
    path, rows = data_dir / "observations" / f"draws_{game}.csv", read(data_dir, game)[0]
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
    # an older row left over from a gap in the yearly data must not hold the newer ones back
    later = waiting[waiting["period"] > last[0]]
    for current in zip(later["period"], later["draw_date"]):
        if not quality.follows(last, current, CALENDARS[game]):
            break
        last, take = current, take + 1
    return quality.union(observations, later.head(take)), waiting

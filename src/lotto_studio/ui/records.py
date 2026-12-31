"""The user's own records: export and validated import. No Streamlit, no file I/O.

Records live only in the caller's session. Uploaded content is untrusted: sizes are
capped, every field is checked against a fixed form and nothing free-text is kept.
"""
from __future__ import annotations

import csv
import io
import json
import re
from typing import Any, Mapping, Sequence

from ..domain.conditions import CONDITION_IDS
from ..domain.games import GAMES, PICK
from ..domain.models import RequestError, history_hash, parse_request
from .messages import translate

MAX_BYTES = 1_000_000  # 與瀏覽器端 1 MB 上限一致
MAX_ROWS = 1000
FORMAT = "lotto_studio_records"
CSV_COLUMNS = ("game", *(f"n{i}" for i in range(1, PICK + 1)), "second", "seed",
               "rng_version", "history_hash", "previous_draw", "previous_source")
NOTE_MARK = "#來源顯名"  # first cell of a CSV row that carries attribution, not a record
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n", "＝", "＋", "－", "＠")
_SETTING_KEYS = frozenset({"m", "mode", "h4_disjoint", "h6_second_disjoint", "conditions",
                           "relax_order", "include", "exclude", "include_second",
                           "exclude_second", "include_scope"})
_RECORD_KEYS = frozenset({"game", "main", "second", "seed", "rng_version", "history_hash",
                          "previous_draw", "previous_source", "settings",
                          "bought", "draw_period", "research"})
# research exclusions of a result (T-187), never part of its settings
_RESEARCH_KEYS = frozenset({"applied", "released", "excluded", "through", "conditions_relaxed"})
_RULE_ID = re.compile(r"X(0[1-9]|10)(-[0-9]{1,3}([.][0-9]{1,3})?){0,2}")
_RNG = re.compile(r"[A-Za-z][A-Za-z0-9._/-]{0,63}")
_HASH = re.compile(r"[0-9a-f]{64}")
_INT = re.compile(r"[0-9]{1,10}")
_PERIOD = re.compile(r"[0-9]{3}(?!000000)[0-9]{6}")  # 與 prize.read_period 相同

Record = dict[str, Any]


class RecordError(ValueError):
    """Message is shown to the user."""


def _years(history: Sequence[Mapping[str, Any]]) -> list[int]:
    """ROC years of the 9-digit periods of a request's history."""
    return sorted({int(item["period"][:-6]) for item in history
                   if _PERIOD.fullmatch(item["period"])})


def from_result(request: Mapping[str, Any], response: Any) -> list[Record]:
    """A record made with history also keeps that history's years (`data_years`), which an
    export needs when no data is loaded any more (SPEC 8.4). No draw is kept with them."""
    settings = {k: v for k, v in request.items() if k in _SETTING_KEYS}
    previous = request.get("previous_draw")
    years = _years(request.get("history", ()))
    kept = {"data_years": years} if years else {}
    return [{**kept,
        "game": request["game"], "main": list(t.main), "second": t.second,
        "seed": response.seed, "rng_version": response.rng_version,
        "history_hash": response.history_hash,
        "previous_draw": list(previous["main"]) if previous else None,
        "previous_source": response.previous_source, "settings": settings,
    } for t in response.tickets]


def from_history(record: Record) -> bool:
    """Whether the record was made with loaded history."""
    return (record.get("previous_source") == "history"
            or record.get("history_hash") not in (None, history_hash(())))


def official_use(records: Sequence[Record]) -> tuple[list[str], list[str]]:
    """(games with records made with loaded history, games with records whose previous draw
    came from the daily result page): what an exported file has to attribute (SPEC 8.4)."""
    history = {r["game"] for r in records if from_history(r)}
    daily = {r["game"] for r in records if r.get("previous_source") == "daily"}
    return [g for g in GAMES if g in history], [g for g in GAMES if g in daily]


def to_json(records: Sequence[Record], notes: Sequence[str] = ()) -> str:
    """Identical settings are stored once and referenced, to stay within the import limit.
    `notes` is the attribution of an exported file; importing passes over it.
    `data_years` and `research` are lists beside the rows, not fields of them: an earlier
    version, which refuses a row with an unknown field, still imports the file."""
    settings: list[str] = []
    rows = []
    for record in records:
        row = {k: v for k, v in record.items() if k != "settings"}
        row.pop("data_years", None)  # beside the rows, see above
        row.pop("research", None)
        if record.get("settings") is not None:
            text = json.dumps(record["settings"], sort_keys=True, separators=(",", ":"))
            if text not in settings:
                settings.append(text)
            row["settings_ref"] = settings.index(text)
        rows.append(row)
    head: dict[str, Any] = {"attribution": list(notes)} if notes else {}
    years = [record.get("data_years") for record in records]
    if any(years):
        head["data_years"] = years
    research = [record.get("research") for record in records]
    if any(research):
        head["research"] = research
    return json.dumps({"format": FORMAT, "version": 1, **head,
                       "settings": [json.loads(s) for s in settings], "records": rows},
                      ensure_ascii=False, separators=(",", ":"))


def safe_cell(value: Any) -> str:
    """Neutralise spreadsheet formulas (CSV injection)."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(FORMULA_PREFIXES) else text


def research_text(record: Record) -> str:
    """Where a record's excluded numbers came from and what gave way; "" without research."""
    research = record.get("research")
    if not research:
        return ""
    numbers = research.get("excluded")
    said = (f"研究排除（探索性軟限制，使用者自選）：套用 {'、'.join(research['applied']) or '無'}；"
            f"放寬未套用 {'、'.join(research['released']) or '無'}")
    if numbers is not None:
        said += f"；研究排除號 {' '.join(f'{x:02d}' for x in numbers) or '無'}"
    if relaxed := research.get("conditions_relaxed"):
        said += f"；原設定條件自動放寬 {'、'.join(relaxed)}"
    manual = (record.get("settings") or {}).get("exclude")
    if manual:
        said += f"；手動排除號 {' '.join(f'{x:02d}' for x in manual)}"
    return said


def rules_only(records: Sequence[Record]) -> list[Record]:
    """For the copy kept in the browser: of research exclusions only which rules, never the
    numbers they left out, which come from draws (D-081)."""
    return [r if "research" not in r else
            {**r, "research": {k: v for k, v in r["research"].items() if k != "excluded"}}
            for r in records]


def to_csv(records: Sequence[Record], notes: Sequence[str] = ()) -> str:
    """`notes` follow the records, one row each, so that the header stays the first line.
    A record made with research exclusions gets a note row of its own after them."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    for r in records:
        previous = r.get("previous_draw")
        writer.writerow([safe_cell(x) for x in (
            r["game"], *r["main"], r.get("second"), r.get("seed"), r.get("rng_version"),
            r.get("history_hash"), " ".join(map(str, previous)) if previous else "",
            r.get("previous_source"))])
    marked = [f"第 {i} 筆紀錄｜{said}" for i, r in enumerate(records, 1) if (said := research_text(r))]
    writer.writerows((NOTE_MARK, safe_cell(line)) for line in (*notes, *marked))
    return out.getvalue()


def _numbers(game: str, value: Any, name: str) -> list[int]:
    try:  # reuse the engine contract: six distinct integers within the game's pool
        request = parse_request({"game": game, "m": 1, "previous_draw": {"main": value}})
    except (RequestError, TypeError) as exc:
        raise RecordError(f"{name}必須是 {PICK} 個 1～{GAMES[game].n} 且不重複的整數") from exc
    return list(request.previous_draw or ())


def research_of(game: str, raw: Any) -> dict[str, Any]:
    """The research part of a record, checked against its fixed form. `excluded` is absent
    from the copy kept in the browser: the numbers come from draws (D-081)."""
    if (not isinstance(raw, Mapping) or set(raw) - _RESEARCH_KEYS
            or {"applied", "released"} - set(raw)):
        raise RecordError("research 欄位不符")
    for key in ("applied", "released"):
        ids = raw[key]
        if (not isinstance(ids, list) or len(ids) > 30
                or any(not isinstance(x, str) or not _RULE_ID.fullmatch(x) for x in ids)):
            raise RecordError("research 規則格式不符")
    through = raw.get("through")
    if through is not None and (not isinstance(through, str) or not _PERIOD.fullmatch(through)):
        raise RecordError("research 期別格式不符")
    numbers = raw.get("excluded", [])
    if (not isinstance(numbers, list)
            or any(type(x) is not int or not 1 <= x <= GAMES[game].n for x in numbers)
            or numbers != sorted(set(numbers))):
        raise RecordError("research 排除號格式不符")
    conditions = raw.get("conditions_relaxed", [])
    if not isinstance(conditions, list) or any(c not in CONDITION_IDS for c in conditions):
        raise RecordError("research 條件格式不符")
    return dict(raw)


def _check_second(second: Any, top: int | None) -> None:
    """`top`: the game's highest second number; none for a game without one."""
    if top:
        if type(second) is not int or not 1 <= second <= top:
            raise RecordError(f"第二區必須是 1～{top} 的整數")
    elif second is not None:
        raise RecordError("大樂透不需填第二區")


def _check_seed(seed: Any) -> None:
    if seed is not None and (type(seed) is not int or not 0 <= seed < 2**32):
        raise RecordError("種子超出範圍")


def _check_form(key: str, value: Any, pattern: re.Pattern[str]) -> None:
    if value is not None and (not isinstance(value, str) or not pattern.fullmatch(value)):
        raise RecordError(f"{key} 格式不符")


def _check_settings(game: str, settings: Any) -> None:
    """Stored settings must still make a request of the current version."""
    if settings is not None:
        if not isinstance(settings, Mapping) or set(settings) - _SETTING_KEYS:
            raise RecordError("settings 欄位不符")
        try:
            parse_request({**settings, "game": game})
        except RequestError as exc:
            raise RecordError(f"產生設定不符合目前版本（舊版紀錄不支援匯入）：{translate(str(exc))}") from exc
        except (ValueError, TypeError, OverflowError, RecursionError) as exc:
            raise RecordError("settings 內容不符合引擎格式") from exc


def _check_years(years: Any) -> None:
    if (not isinstance(years, list) or not 0 < len(years) <= 1000
            or any(type(y) is not int or not 0 <= y <= 999 for y in years)
            or years != sorted(set(years))):
        raise RecordError("data_years 格式不符")


def _validate(raw: Mapping[str, Any]) -> Record:
    game = raw.get("game")
    if not isinstance(game, str) or game not in GAMES:
        raise RecordError("game 必須是 L 或 P")
    main = _numbers(game, raw.get("main"), "第一區號碼")
    second, top = raw.get("second"), GAMES[game].second_n
    _check_second(second, top)
    seed = raw.get("seed")
    _check_seed(seed)
    record: Record = {"game": game, "main": main, "second": second, "seed": seed}
    for key, pattern in (("rng_version", _RNG), ("history_hash", _HASH)):
        value = raw.get(key)
        _check_form(key, value, pattern)
        record[key] = value
    previous = raw.get("previous_draw")
    record["previous_draw"] = None if previous is None else _numbers(game, previous, "上期號碼")
    source = raw.get("previous_source")
    if source not in (None, "user", "daily", "history"):
        raise RecordError("previous_source 格式不符")
    record["previous_source"] = source
    settings = raw.get("settings")
    _check_settings(game, settings)
    record["settings"] = settings
    years = raw.get("data_years")
    if years is not None:
        _check_years(years)
        record["data_years"] = years
    if raw.get("research") is not None:
        record["research"] = research_of(game, raw["research"])
    # both or neither: a ticket is bought for one period, else it was only generated
    bought, period = raw.get("bought"), raw.get("draw_period")
    if bought is not None or period is not None:
        if bought is not True or not isinstance(period, str) or not _PERIOD.fullmatch(period):
            raise RecordError("購買標記須同時有 bought=true 與 9 位期別")
        record.update(bought=True, draw_period=period)
    return record


def _check_rows(count: int) -> None:
    if count > MAX_ROWS:
        raise RecordError(f"超過 {MAX_ROWS} 列上限，整個檔案未匯入")


def _from_json(text: str) -> tuple[list[Record], list[str]]:
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise RecordError("不是有效的 JSON") from exc
    if not isinstance(data, dict) or data.get("format") != FORMAT or data.get("version") != 1 \
            or not isinstance(data.get("records"), list) \
            or not isinstance(data.get("settings", []), list):
        raise RecordError("不是本工具匯出的紀錄格式")
    rows, settings = data["records"], data.get("settings", [])
    _check_rows(len(rows))
    years = data.get("data_years")
    if not isinstance(years, list) or len(years) != len(rows):  # cannot be told apart
        years = [None] * len(rows)
    research = data.get("research")
    if research is not None and (not isinstance(research, list) or len(research) != len(rows)):
        raise RecordError("research 與紀錄筆數不符")  # sources must not be mixed up
    research = research or [None] * len(rows)
    records, errors = [], []
    for index, row in enumerate(rows, 1):
        try:
            if not isinstance(row, dict) or set(row) - (_RECORD_KEYS - {"settings"}) - {"settings_ref"}:
                raise RecordError("欄位不符")
            raw = dict(row)
            ref = raw.pop("settings_ref", None)
            if ref is not None:
                if type(ref) is not int or not 0 <= ref < len(settings):
                    raise RecordError("settings_ref 不存在")
                raw["settings"] = settings[ref]
            records.append(_validate({**raw, "data_years": years[index - 1],
                                      "research": research[index - 1]}))
        except RecordError as exc:
            errors.append(f"第 {index} 筆：{exc}")
    return records, errors


def _cell_int(text: str, name: str) -> int | None:
    if not text:
        return None
    if not _INT.fullmatch(text):
        raise RecordError(f"{name} 必須是整數")
    return int(text)


def _from_row(cells: list[str]) -> Record:
    if len(cells) != len(CSV_COLUMNS):
        raise RecordError(f"欄數應為 {len(CSV_COLUMNS)}")
    if any(c.startswith(FORMULA_PREFIXES) for c in cells):
        raise RecordError("儲存格以公式字元開頭（= + - @ 等），已拒絕")
    row = dict(zip(CSV_COLUMNS, cells))
    previous = row["previous_draw"].split()
    return _validate({
        "game": row["game"],
        "main": [_cell_int(row[f"n{i}"], f"n{i}") for i in range(1, PICK + 1)],
        "second": _cell_int(row["second"], "second"),
        "seed": _cell_int(row["seed"], "seed"),
        "rng_version": row["rng_version"] or None,
        "history_hash": row["history_hash"] or None,
        "previous_draw": [_cell_int(x, "previous_draw") for x in previous] if previous else None,
        "previous_source": row["previous_source"] or None,
    })


def _is_note(cells: list[str]) -> bool:
    """A spreadsheet program pads a short row with empty cells when it saves."""
    return cells[0] == NOTE_MARK and not any(cells[2:])


def _from_csv(text: str) -> tuple[list[Record], list[str]]:
    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        if tuple(next(reader, ())) != CSV_COLUMNS:
            raise RecordError("標題列必須是：" + ",".join(CSV_COLUMNS))
        rows = []
        for cells in reader:
            if cells and not _is_note(cells):
                rows.append((reader.line_num, cells))
                _check_rows(len(rows))
    except csv.Error as exc:
        raise RecordError("CSV 格式無法解析") from exc
    records, errors = [], []
    for line, cells in rows:
        try:
            records.append(_from_row(cells))
        except RecordError as exc:
            errors.append(f"第 {line} 列：{exc}")
    return records, errors


def _identity(record: Record) -> tuple[str, str | None, str | None]:
    """(ticket, settings, bought mark). A previous draw counts only when the user typed it:
    the browser copy keeps no other (device_store.stored_record)."""
    previous = record.get("previous_draw") if record.get("previous_source") == "user" else None
    ticket = [record["game"], sorted(record["main"]), record.get("second"), record.get("seed"),
              record.get("rng_version"), record.get("history_hash"),
              previous and sorted(previous), record.get("previous_source")]
    settings = record.get("settings")
    if research := record.get("research"):  # by its rules: the browser copy has no numbers
        settings = [settings, research["applied"], research["released"]]
    mark = [record["draw_period"]] if record.get("bought") else None
    return tuple(None if part is None else json.dumps(part, sort_keys=True)  # type: ignore[return-value]
                 for part in (ticket, settings, mark))


def not_held(held: Sequence[Record], incoming: Sequence[Record]) -> list[Record]:
    """The incoming records an import still has to add, in file order (T-148).

    A row is skipped when a held record already has everything in it: the same ticket, and
    the same settings and bought mark where the row carries them (a CSV carries neither).
    Each held record covers one row only, so rows that are equal within one file are all
    kept, up to the number the file has.
    """
    free: dict[str, list[tuple[str | None, str | None]]] = {}
    for record in held:
        ticket, *rest = _identity(record)
        free.setdefault(ticket, []).append(tuple(rest))  # type: ignore[arg-type]
    keys = [_identity(record) for record in incoming]
    covered: set[int] = set()

    def cover(index: int, exact: bool) -> None:
        ticket, settings, mark = keys[index]
        spare = free.get(ticket, [])
        for position, (has_settings, has_mark) in enumerate(spare):
            if ((settings == has_settings or (not exact and settings is None))
                    and (mark == has_mark or (not exact and mark is None))):
                del spare[position]
                covered.add(index)
                return

    for index in range(len(keys)):  # equal records first, so a poorer row takes no richer one
        cover(index, exact=True)
    for index in sorted(range(len(keys)), key=lambda i: keys[i][1:].count(None)):
        if index not in covered:
            cover(index, exact=False)
    return [record for index, record in enumerate(incoming) if index not in covered]


def parse_upload(filename: str, data: bytes) -> tuple[list[Record], list[str]]:
    """Return (valid records, problems). A file-level problem yields no records."""
    try:
        if len(data) > MAX_BYTES:
            raise RecordError("檔案超過 1 MB 上限")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise RecordError("檔案不是 UTF-8 文字") from exc
        suffix = filename.lower().rsplit(".", 1)[-1]
        if suffix == "json":
            return _from_json(text)
        if suffix == "csv":
            return _from_csv(text)
        raise RecordError("只接受 .json 或 .csv")
    except RecordError as exc:
        return [], [str(exc)]

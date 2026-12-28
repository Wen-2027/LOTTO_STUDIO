"""Opt-in copy of the settings and the records in this browser (T-86). Off by default.

The component (device_store.js) moves one text in and out of localStorage. What comes back is
untrusted: it goes through the parsers of the two file imports. Nothing is written before the
stored copy has been read, and a copy that cannot be read in full is left as it is.

A page that reconnects to a new session brings the settings on its screen (widgets.py). If
it was already saving here, they are its own and win over the stored ones; what the screen
did not carry comes from the stored copy, and saving goes on (T-116).

A rerun that starts before the browser has drawn the restored values sends the old ones back
(a tap right after the page appears). So until the browser answers that it has drawn them,
nothing is written and a value found back at its default is restored again.

Settings opened from the address (T-89) never replace the stored ones by themselves: the
stored settings are written back as they were until the user changes a setting or says so.

No token, key or draw data is stored (D-081): a record keeps its previous draw only when
the user typed it, never when it came from a data source.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

import streamlit as st

from ..domain.conditions import DEFAULT_RELAX_ORDER, default_conditions
from ..domain.games import GAMES
from ..domain.models import INCLUDE_SCOPES, Request
from . import order_view, panel, profile_view, records_view
from .limits import DEFAULT_TICKETS, ticket_cap
from .profile import ProfileError, build_profile, parse_profile
from .records import MAX_BYTES, MAX_ROWS, Record, parse_upload, to_json
from .texts import GAME_NAMES
from .widgets import ADOPTED, session_settled

LABEL = "在這台裝置記住設定與紀錄"
CLEAR_LABEL = "清除本機保存"
ADOPT_LABEL = "改存這份（覆蓋本機原設定）"
FORMAT, VERSION = "lotto-studio/device", 1
MAX_STORED = 2_000_000  # characters: records (1 MB) and two settings files, escaped
SHOWN_PROBLEMS = 20

_ON, _GEN, _TOGGLE = "persist_on", "persist_gen", "persist_toggle_"  # toggle: one key per _GEN
_PENDING, _ACK, _RUN = "persist_pending", "persist_ack", "persist_run"
MAX_RETRIES = 5
_SHARED = ("w_game", "w_m", "w_mode", "w_h4", "w_h6", "w_include_scope", "relax_order")
_LOADED, _FORGET, _NO_STORAGE = "persist_loaded", "persist_forget", "persist_unavailable"
_FROM_URL = "persist_from_url"  # T-89: the address's settings win over the stored ones
_NUMBER_KEYS = ("include", "exclude", "include2", "exclude2", "tails")  # suffixes of w_<game>_
_PROBLEMS, _LAST, _SKIPPED = "persist_problems", "persist_last", "persist_skipped"
_HELD, _BASE = "persist_held", "persist_base"  # T-89: stored settings kept; screen as opened
_COMPONENT = "device_store"
_JS = Path(__file__).with_name("device_store.js").read_text("utf-8")

UNREADABLE = "本機保存的內容無法讀取，沒有套用。"
UNTOUCHED = (f"保存的那一份原樣留在瀏覽器；開啟「{LABEL}」會用目前畫面的內容覆蓋它，"
             f"或按「{CLEAR_LABEL}」刪除（都在「設定」頁）。")
UNAVAILABLE = "這個瀏覽器不允許本機保存（可能是無痕模式或封鎖了網站資料）。"
FAILED = "寫入本機保存失敗（空間不足或瀏覽器不允許），瀏覽器裡的內容可能是舊的。"
REMOVED = "本機保存已在別處清除（例如另一個分頁），本分頁已停止保存。"
TOO_BIG = "紀錄超過 1 MB，本機保存停止更新（保留上一份）；請下載紀錄檔，或清除部分紀錄。"
ADDRESS_NOT_SAVED = ("網址帶入的設定**尚未**寫入本機保存，這台裝置原本保存的設定原樣保留（紀錄照常保存）。"
                     f"自己改任何設定，或按「{ADOPT_LABEL}」，就會用畫面上的設定覆蓋本機原設定。")
KEPT_SETTINGS = ("讀到本機保存前，設定已先改過，保存的設定沒有套用，那一份原樣留在瀏覽器："
                 f"重新整理即可還原；開啟「{LABEL}」則改存目前畫面的內容。")


@dataclass
class Stored:
    """What of a stored text passed the checks."""
    game: str | None = None
    settings: dict[str, Request] = field(default_factory=dict)
    tails: dict[str, list[int]] = field(default_factory=dict)
    scope: str | None = None
    records: list[Record] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    numbers: bool = True  # False: an address that carries no chosen or excluded numbers


def stored_record(record: Record) -> Record:
    """The previous draw stays only when the user typed it: a data source's is draw data."""
    if record.get("previous_source") == "user":
        return record
    return {**record, "previous_draw": None}


def pack(game: str, profiles: Mapping[str, str], tails: Mapping[str, Sequence[int]],
         scope: str, records: str) -> str:
    return json.dumps({"format": FORMAT, "version": VERSION, "game": game,
                       "profiles": dict(profiles), "tails": dict(tails), "scope": scope,
                       "records": records}, ensure_ascii=False, separators=(",", ":"))


def _bytes(text: object) -> bytes:
    if not isinstance(text, str):
        raise ProfileError("內容不是文字")
    return text.encode("utf-8", "surrogatepass")  # a lone surrogate is refused by the parser


def unpack(text: str) -> Stored:
    """Never raises: the text may hold anything at all."""
    out = Stored()
    try:
        if len(text) > MAX_STORED:
            raise ValueError("too long")
        raw = json.loads(text)
        if (not isinstance(raw, dict) or raw.get("format") != FORMAT
                or type(raw.get("version")) is not int or raw["version"] != VERSION):
            out.problems.append(UNREADABLE + "（格式或版本不符）")
            return out
        unpack_settings(raw, out)
        out.records, errors = parse_upload("device.json", _bytes(raw.get("records")))
        out.problems += [f"紀錄：{e}" for e in errors]
    except Exception:  # a broken copy must never stop the page, whatever breaks on it
        return Stored(problems=[UNREADABLE])
    return out


def unpack_settings(raw: Mapping[str, Any], out: Stored) -> None:
    profiles, tails = raw.get("profiles"), raw.get("tails")
    if not isinstance(profiles, dict) or not isinstance(tails, dict):
        out.problems.append("設定：內容格式不符")
        return
    for code in GAMES:
        if code not in profiles:
            continue
        try:
            request = parse_profile(_bytes(profiles[code]))
            if request.game.code != code:
                raise ProfileError("彩種不符")
        except ProfileError as exc:
            out.problems.append(f"{GAME_NAMES[code]}設定：{exc}")
            continue
        out.settings[code] = request
        digits = tails.get(code, [])
        if (isinstance(digits, list) and all(type(d) is int and 0 <= d <= 9 for d in digits)
                and len(set(digits)) == len(digits)):
            out.tails[code] = digits
        else:
            out.problems.append("設定：排除尾數格式不符")
    if raw.get("game") in tuple(GAMES):
        out.game = raw["game"]
    if raw.get("scope") in INCLUDE_SCOPES:
        out.scope = raw["scope"]


def profile_of(code: str) -> str:
    """One game's settings as a settings file, excluded tails kept apart from the numbers."""
    state, game = st.session_state, GAMES[code]
    manual = panel.manual_numbers(game)
    manual.pop("exclude", None)
    if exclude := sorted(state.get(f"w_{code}_exclude", [])):
        manual["exclude"] = exclude
    h4, h6 = state.get("w_h4", True), state.get("w_h6", True)
    m = min(int(state.get("w_m", DEFAULT_TICKETS)), ticket_cap(game, h4, h6))
    return build_profile(code, state.get("w_mode", "auto_relax"), m, h4,
                         h6 if game.second_n else True, panel.all_cards(game),
                         order_view.current_order(), manual)


def _pristine() -> bool:
    """No setting differs from a new session's (the game chosen on screen aside): restoring
    then overwrites nothing."""
    state = st.session_state
    if state.get("w_include_scope", "set") != "set":
        return False
    for code, game in GAMES.items():
        default = build_profile(
            code, "auto_relax", DEFAULT_TICKETS, True, True,
            {cid: c.to_dict() for cid, c in default_conditions(game).items()},
            DEFAULT_RELAX_ORDER)
        if state.get(f"w_{code}_tails"):
            return False
        try:
            if parse_profile(profile_of(code).encode("utf-8")) != parse_profile(default.encode("utf-8")):
                return False
        except ProfileError:
            return False
    return True


def _screen() -> str:
    """The settings on screen, the game shown aside: a different text is a changed setting."""
    state = st.session_state
    return json.dumps([[profile_of(code), sorted(state.get(f"w_{code}_tails", []))]
                       for code in GAMES] + [state.get("w_include_scope", "set")])


@contextmanager
def app_change() -> Iterator[None]:
    """Around a correction the app itself makes to a setting: it is not the user's change,
    so it does not give up the stored settings (T-89)."""
    state = st.session_state
    untouched = state.get(_BASE) is not None and _screen() == state[_BASE]
    yield
    if untouched:
        state[_BASE] = _screen()


def _adopt() -> None:
    st.session_state.pop(_HELD, None)


def _release_if_changed() -> None:
    state = st.session_state
    if state.get(_HELD) and not state.get(_PENDING) and _screen() != state.get(_BASE):
        _adopt()


def _set_on(value: bool) -> None:
    """A change not made with the toggle: its next key is new, so no old value of the browser
    can undo it (that would read as the user switching it off)."""
    state = st.session_state
    state[_ON] = value
    state[_GEN] = state.get(_GEN, 0) + 1


def _widgets() -> dict[str, Any]:
    state = st.session_state
    return {key: state[key] for key in list(state)
            if key in _SHARED or str(key).startswith(("w_L_", "w_P_"))}


def _same(a: object, b: object) -> bool:
    return (list(a) if isinstance(a, tuple) else a) == (list(b) if isinstance(b, tuple) else b)


def _settle() -> None:
    """Before the widgets are drawn, while the browser has not confirmed a restore."""
    state = st.session_state
    pending = state.get(_PENDING)
    acked = state.pop(_ACK, False)
    if not pending:
        return
    written, retries = pending
    # a third value is the user's own change since: it stays
    written = {k: (old, new) for k, (old, new) in written.items()
               if _same(state.get(k), old) or _same(state.get(k), new)}
    reverted = [k for k, (_, new) in written.items() if not _same(state.get(k), new)]
    if not reverted:
        if acked:
            del state[_PENDING]
        else:
            state[_PENDING] = (written, retries)
    elif retries < MAX_RETRIES:
        for key in reverted:
            state[key] = written[key][1]
        state[_PENDING] = (written, retries + 1)
    else:
        del state[_PENDING]


def _write_settings(stored: Stored) -> None:
    """Widget state of the given settings (only before the widgets are drawn). The chosen
    game goes last, so the settings shared by both games are its own."""
    state = st.session_state
    for code in sorted(stored.settings, key=lambda c: c == stored.game):
        profile_view.apply(stored.settings[code])
    for code, digits in stored.tails.items():
        state[f"w_{code}_tails"] = digits
    if stored.game:
        state["w_game"] = stored.game
    if stored.scope:
        state["w_include_scope"] = stored.scope


def apply_url(stored: Stored) -> None:
    """Settings opened from the address (T-89): the stored copy then restores the records, and
    the chosen and excluded numbers when the address carries none."""
    state = st.session_state
    keys = [f"w_{code}_{suffix}" for code in GAMES for suffix in _NUMBER_KEYS]
    held = {key: state[key] for key in keys if key in state}
    _write_settings(stored)
    if not stored.numbers:  # applying the settings emptied them: put back what there was
        for key in keys:
            if key in held:
                state[key] = held[key]
            else:
                state.pop(key, None)
    state[_FROM_URL] = "all" if stored.numbers else "settings"
    state[_BASE] = _screen()


def _restore_numbers(stored: Stored) -> None:
    """The stored copy's numbers, where none are chosen yet (the address carried none)."""
    state = st.session_state
    written = {}
    for code, request in stored.settings.items():
        lists = (request.include, request.exclude, request.include_second,
                 request.exclude_second, stored.tails.get(code, []))
        for suffix, numbers in zip(_NUMBER_KEYS, lists):
            key = f"w_{code}_{suffix}"
            if numbers and not state.get(key):
                state[key] = list(numbers)
                written[key] = ([], list(numbers))
    if written:  # as in a full restore: a stale browser must not undo it
        state[_PENDING] = (written, 0)


def _apply(stored: Stored, keep: set[str]) -> None:
    """Callback time only: writes widget state. `keep`: keys whose value on screen stays."""
    state = st.session_state
    mine = {key: state[key] for key in keep if key in state}
    chosen = state.get("w_game", "L")  # "L" is a new session's: anything else was tapped
    for code in ("P", "L"):  # every key at its default first: what a stale browser sends back
        profile_view.reset(code)
    before = _widgets()
    _write_settings(stored)
    if chosen != "L":
        state["w_game"] = chosen
    for key, value in mine.items():
        state[key] = value
    written = {key: (before.get(key), new) for key, new in _widgets().items()
               if not _same(before.get(key), new)}
    if written:
        state[_PENDING] = (written, 0)


def _keep_stored(value: object, stored: Stored, numbers: bool) -> None:
    """Opened from the address: restore the numbers it did not carry, and hold the stored
    settings unless the user has changed one already."""
    state = st.session_state
    untouched = _screen() == state.get(_BASE)
    if numbers:
        _restore_numbers(stored)
    if untouched and stored.settings and not stored.problems:
        raw = json.loads(str(value))  # read in full by unpack
        state[_HELD] = {key: raw.get(key) for key in ("game", "profiles", "tails", "scope")}
        state[_LAST] = dict(raw["profiles"])  # an invalid screen later keeps these stored
        state[_BASE] = _screen()


def _restore(value: object, saving: bool) -> None:
    """`saving`: this page had already read or written the copy (it has reconnected)."""
    state = st.session_state
    if value is None:
        return
    stored = unpack(value) if isinstance(value, str) else Stored(problems=[UNREADABLE])
    from_url = state.get(_FROM_URL)
    own = state.get(ADOPTED, set()) if saving else set()  # empty unless reconnected
    skipped = not from_url and bool(stored.settings) and not own and not _pristine()
    if stored.settings and not skipped and not from_url:
        _apply(stored, own)
    elif from_url:
        _keep_stored(value, stored, from_url == "settings")
    state[_SKIPPED] = skipped
    if stored.records:  # what this session already holds stays, and has the room first
        held = records_view.records()
        kept = [stored_record(r) for r in held]
        new = [r for r in stored.records if r not in kept]
        state["records"] = new[:MAX_ROWS - len(held)] + held
    state[_PROBLEMS] = stored.problems
    _set_on(not stored.problems and not skipped)  # never written over unasked
    if not stored.problems and not skipped:
        kept = "；設定以網址帶入的為準" if from_url else ""
        st.toast(f"已還原這台裝置保存的內容（紀錄 {len(stored.records)} 筆{kept}）。")


def receive(message: object) -> None:
    """One message of the browser, which may hold anything at all."""
    state = st.session_state
    if not isinstance(message, dict):
        return
    if message.get("unavailable"):
        state[_LOADED], state[_NO_STORAGE] = True, True
        _set_on(False)
    elif message.get("failed"):
        state[_PROBLEMS] = [FAILED]
    elif message.get("removed"):
        state[_PROBLEMS] = [REMOVED]
        _set_on(False)
    elif message.get("applied"):
        state[_ACK] = True
    elif not state.get(_LOADED) and ("value" in message or message.get("big")):
        state[_LOADED] = True
        _restore("" if message.get("big") else message["value"], bool(message.get("saving")))


def _records() -> str | None:
    """The records to store; None when they are more than an import takes."""
    text = to_json([stored_record(r) for r in records_view.records()])
    return None if len(text.encode("utf-8")) > MAX_BYTES else text


def _text() -> str | None:
    state = st.session_state
    if (records := _records()) is None:
        return None
    if held := state.get(_HELD):
        return pack(held["game"], held["profiles"], held["tails"], held["scope"], records)
    last: dict[str, str] = state.setdefault(_LAST, {})
    profiles, tails = {}, {}
    for code in GAMES:
        text = profile_of(code)
        try:
            parse_profile(text.encode("utf-8"))
        except ProfileError:  # invalid for now: the last valid one stays stored
            text = last.get(code, "")
        else:
            last[code] = text
        if text:
            profiles[code] = text
            tails[code] = sorted(state.get(f"w_{code}_tails", []))
    return pack(state.get("w_game", "L"), profiles, tails,
                state.get("w_include_scope", "set"), records)


def _receive() -> None:
    receive(st.session_state[_COMPONENT].get("message"))


def sync() -> None:
    """Mount the component once per run, after the page: what this run changed is included."""
    state = st.session_state
    if not state.get(_LOADED):
        if state.get(ADOPTED) and state.get(_BASE) is not None:
            # opened from the address, then reconnected: the numbers the browser brought
            # are part of the screen as opened, not a change that gives up the stored copy
            state[_BASE] = _screen()
        data = {"op": "read", "max": MAX_STORED}
    elif state.get(_NO_STORAGE):
        data = {"op": "idle"}
    elif state.get(_PENDING):
        state[_RUN] = state.get(_RUN, 0) + 1  # differs each run, so the browser answers again
        data = {"op": "confirm", "run": state[_RUN]}
    elif state.get(_ON) and (text := _text()) is not None:
        data = {"op": "write", "value": text}
    else:
        data = {"op": "clear" if state.get(_FORGET) else "idle"}
    st.components.v2.component("lotto_device_store", js=_JS)(
        key=_COMPONENT, data=data, on_message_change=_receive)
    session_settled()


def forget() -> None:
    """Switch off and delete the stored copy (the switch, the button, a log-out)."""
    state = st.session_state
    state[_FORGET], state[_LOADED] = True, True
    state[_PROBLEMS], state[_SKIPPED] = [], False
    state.pop(_LAST, None)
    state.pop(_PENDING, None)
    state.pop(_HELD, None)
    _set_on(False)


def _toggled(key: str) -> None:
    state = st.session_state
    if state[key]:
        state[_ON], state[_FORGET], state[_PROBLEMS], state[_SKIPPED] = True, False, [], False
        _adopt()  # switched on by hand: what is on screen is saved
    else:
        forget()


def begin() -> None:
    """Top of every page, before any setting is drawn: finish a restore, report problems."""
    _settle()
    _release_if_changed()
    state = st.session_state
    if problems := state.get(_PROBLEMS):
        more = len(problems) - SHOWN_PROBLEMS
        lines = "\n".join(f"- {p}" for p in problems[:SHOWN_PROBLEMS])
        st.warning(f"本機保存：\n{lines}" + (f"\n- 另有 {more} 項未列出" if more > 0 else "")
                   + ("" if problems[0] in (FAILED, REMOVED) else f"\n\n{UNTOUCHED}"))
    if state.get(_SKIPPED):
        st.info(KEPT_SETTINGS)
    if state.get(_HELD) and state.get(_ON):
        st.info(ADDRESS_NOT_SAVED)
        st.button(ADOPT_LABEL, on_click=_adopt)


def controls() -> None:
    """The switch and the clear button, on the settings page."""
    state = st.session_state
    unavailable = bool(state.get(_NO_STORAGE))
    st.subheader("這台裝置")
    key = f"{_TOGGLE}{state.get(_GEN, 0)}"
    state.setdefault(key, bool(state.get(_ON)))
    st.toggle(LABEL, key=key, on_change=_toggled, args=(key,), disabled=unavailable)
    st.caption("預設關閉。開啟後，兩種彩種的選號設定與「我的紀錄」（含購買標記）自動存在這個瀏覽器，"
               "下次開啟時還原。**只限這台裝置的這個瀏覽器，不跨裝置同步；能使用這個瀏覽器的人"
               "都看得到。** 關閉即刪除保存的那一份。")
    st.caption("不保存：「亂數種子」欄位的設定（紀錄內仍含產生當時的種子）、手動輸入的上期號碼、資料來源帶入的上期號碼（還原的紀錄因此沒有這一欄）、"
               "開獎資料、權杖與金鑰。多個分頁同時開啟時，以最後有變動的分頁為準。")
    if unavailable:
        st.warning(UNAVAILABLE)
    elif not state.get(_LOADED):
        st.caption("正在讀取本機保存……")
    elif state.get(_ON) and _records() is None:
        st.warning(TOO_BIG)
    st.button(CLEAR_LABEL, on_click=forget, disabled=unavailable)

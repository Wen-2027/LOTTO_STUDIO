"""T-89: the selection settings in the address (?cfg=), to be carried by a bookmark.

It holds what the two settings files hold, plus excluded tails, scope and the game: no record,
purchase mark, previous draw, seed, token, key or draw data (D-081). The value is untrusted:
bounded, versioned, and checked by the same parsers as the on-device copy.

It is applied on a session's first run only, and leaves the address as soon as any setting
differs from it, so a reload cannot undo what the user changed afterwards. Other query
parameters are left as they are.
"""
from __future__ import annotations

import base64
import json
import re
import zlib

import streamlit as st

from ..domain.games import GAMES
from ..domain.models import INCLUDE_SCOPES
from . import device_store
from .profile import ProfileError

PARAM, VERSION = "cfg", "1"
MAX_VALUE = 4_000    # characters of the address value
MAX_JSON = 30_000    # bytes once inflated
MAKE_LABEL = "把目前設定放進網址"
REMOVE_LABEL = "從網址移除設定"
_BODY = re.compile(r"[A-Za-z0-9_-]+")
_SEEN, _LINK, _PROBLEM = "url_seen", "url_link", "url_problem"

OPENED = ("已套用網址帶入的設定（兩種彩種）。本機保存開啟時，之後保存的是這份設定；紀錄不受網址影響。"
          "之後改任何設定（含彩種），網址裡的設定會自動移除。")
EXPOSED = ("**必選號與排除號會跟著網址走**（編碼不是加密）：網址列、瀏覽紀錄、書籤同步、"
           "平台的請求紀錄都可能看得到，拿到網址的人也看得到。不想留下就不要用這個功能。")


def snapshot() -> str:
    """The settings on screen as compact JSON."""
    state = st.session_state
    return json.dumps({
        "g": state.get("w_game", "L"),
        "p": {code: json.loads(device_store.profile_of(code)) for code in GAMES},
        "t": {code: sorted(state.get(f"w_{code}_tails", [])) for code in GAMES},
        "s": state.get("w_include_scope", "set"),
    }, separators=(",", ":"))


def encode(text: str) -> str:
    packed = base64.urlsafe_b64encode(zlib.compress(text.encode("ascii"), 9))
    return f"{VERSION}.{packed.decode('ascii').rstrip('=')}"


def decode(value: str) -> device_store.Stored:
    """All of the settings or a ProfileError (shown to the user); never anything else."""
    if len(value) > MAX_VALUE:
        raise ProfileError(f"內容超過 {MAX_VALUE:,} 字元上限")
    version, _, body = value.partition(".")
    if version != VERSION:
        raise ProfileError("格式版本不支援")
    out = device_store.Stored()
    try:
        if not _BODY.fullmatch(body):
            raise ValueError("characters")
        inflater = zlib.decompressobj()
        data = inflater.decompress(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)),
                                   MAX_JSON)
        if not inflater.eof or inflater.unused_data:  # cut, over the bound, or padded
            raise ValueError("length")
        raw = json.loads(data.decode("ascii"))
        if (set(raw) != {"g", "p", "t", "s"} or set(raw["p"]) != set(GAMES)
                or set(raw["t"]) != set(GAMES) or raw["g"] not in tuple(GAMES)
                or raw["s"] not in INCLUDE_SCOPES):
            raise ValueError("shape")
        device_store.unpack_settings(
            {"game": raw["g"], "scope": raw["s"], "tails": raw["t"],
             "profiles": {code: json.dumps(p) for code, p in raw["p"].items()}}, out)
    except Exception as exc:  # an address must never stop the page
        raise ProfileError("內容損壞或不完整") from exc
    if out.problems:
        raise ProfileError("；".join(out.problems))
    return out


def _open(value: str) -> None:
    state = st.session_state
    try:
        stored = decode(value)
    except ProfileError as exc:
        state[_PROBLEM] = f"網址裡的設定沒有套用：{exc}。"
        del st.query_params[PARAM]
        return
    device_store.apply_url(stored)
    state[_LINK] = (value, snapshot(), True)


def begin() -> None:
    """Top of every page, before any setting is drawn."""
    state = st.session_state
    if not state.get(_SEEN):
        state[_SEEN] = True
        if (value := st.query_params.get(PARAM)) is not None:
            _open(value)
    if link := state.get(_LINK):
        value, text, _ = link
        if st.query_params.get(PARAM) != value:
            del state[_LINK]
        elif snapshot() != text:
            del st.query_params[PARAM]
            del state[_LINK]
    if problem := state.get(_PROBLEM):
        st.warning(problem)
    elif (link := state.get(_LINK)) and link[2]:
        st.info(OPENED)


def _make() -> None:
    state = st.session_state
    text = snapshot()
    value = encode(text)
    st.query_params[PARAM] = value
    state[_LINK] = (value, text, False)
    state.pop(_PROBLEM, None)


def _remove() -> None:
    st.query_params.pop(PARAM, None)
    st.session_state.pop(_LINK, None)


def controls() -> None:
    """The action on the settings page."""
    st.subheader("帶到別的裝置")
    st.caption("按下後，兩種彩種的選號設定（策略、注數、模式、零重疊開關、放寬順序、必選／排除號、"
               "排除尾數、必選號範圍）寫進網址列；把那一頁加入書籤，在別的裝置開啟書籤即帶入。"
               "不放入：我的紀錄、購買標記、上期號碼、亂數種子、開獎資料、權杖與金鑰。")
    st.warning(EXPOSED)
    try:
        decode(encode(snapshot()))
    except ProfileError as exc:
        st.warning(f"目前設定不合法，暫時無法放進網址：{exc}")
        st.button(MAKE_LABEL, disabled=True)
    else:
        st.button(MAKE_LABEL, on_click=_make)
    if st.session_state.get(_LINK):
        st.success("設定已在網址列：現在把這一頁加入書籤。之後改任何設定（含彩種），"
                   "網址裡的設定會自動移除，需要時再按一次。")
        st.button(REMOVE_LABEL, on_click=_remove)

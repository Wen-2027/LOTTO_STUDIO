"""Private draw data that the visitor's own browser brings (T-81, D-081).

The server holds no credential. The component (remote.js) reads the ciphertext from the
private repository with a token kept in the browser, decrypts it there with a key kept
there, and sends the decrypted bundle. This module believes nothing the browser says:
the bundle counts only if the NAS's signature holds (bundle.open_plain), its time is not
before the floor, and every check of its contents passes. How long GitHub has been out of
reach is the browser's word: it is shown as such and changes no check.

An accepted bundle lives in this session's state only, for HOLD_SECONDS at most; no
cache, module global, file or log takes it. Who may open the app is decided by the
platform's private viewer list alone: st.user holds no Community Cloud account since
Streamlit 1.42, so there is no second check to make here. A visitor without token and
key gets no data.

Settings, none of them a secret and all required: REPO_ENV_VAR "owner/name",
MIN_TIME_ENV_VAR the fixed minimum time of a bundle, VERIFY_KEY_ENV_VAR the public key
that `data_cli.py publish` prints. A token or key in the deployment's settings is
refused, so that none is left with the platform by mistake.
"""
from __future__ import annotations

import base64
import os
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import streamlit as st

if TYPE_CHECKING:  # an app without remote data never loads the data modules
    from ..data.bundle import Bundle
    from ..data.reader import MemoryFloor

REPO_ENV_VAR = "LOTTO_STUDIO_BUNDLE_REPO"
MIN_TIME_ENV_VAR = "LOTTO_STUDIO_BUNDLE_MIN_TIME"  # YYYY-MM-DDTHH:MM:SSZ
VERIFY_KEY_ENV_VAR = "LOTTO_STUDIO_BUNDLE_VERIFY_KEY"
SECRET_NAMES = ("LOTTO_BUNDLE_KEY", "LOTTO_STUDIO_BUNDLE_REPO_TOKEN",
                "LOTTO_STUDIO_BUNDLE_WRITE_TOKEN")
HOLD_SECONDS = 12 * 3600
MAX_LATE = 24 * 60  # minutes

SECRETS_PRESENT = ("部署設定中有權杖、金鑰或登入密鑰，已停用遠端資料。請從 secrets 移除"
                   f"（{'、'.join(SECRET_NAMES)}、[auth]）；曾放入的權杖與金鑰請更換。")
BAD_SETTINGS = {  # by exception class name
    "BadRepoName": f"資料庫名稱（{REPO_ENV_VAR}）未設定或格式不符（應為「擁有者/名稱」），不載入。",
    "BadMinTime": (f"未設定資料包最低時間（{MIN_TIME_ENV_VAR}），"
                   "格式不是 YYYY-MM-DDTHH:MM:SSZ，或早於 2026-12（年份須為西元），不載入。"),
    "BadKey": (f"驗證公鑰（{VERIFY_KEY_ENV_VAR}）未設定或格式不符，不載入。請填 NAS 發布結果的"
               " verify_key（以 ed25519: 開頭）；若填的是解密金鑰，請立即移除並更換。"),
}
REFUSALS = {  # the server's own checks, by exception class name
    "BadSignature": "資料包簽章不符，拒絕載入。",
    "StaleBundle": "資料包早於固定最低時間或本次執行已接受的版本，拒絕載入。",
    "FutureBundle": "資料包建立時間超前目前時間，拒絕載入。",
}
BAD_BUNDLE = "資料包格式不符，拒絕載入。"
WAITING = "正在等待瀏覽器讀取並解密。"
EXPIRED = "已載入超過 12 小時，等待瀏覽器重新讀取。"
GONE = {  # why the browser has nothing to send; remote.js shows the same texts
    "setup": "此裝置尚未設定唯讀權杖與金鑰。",
    "logout": "此裝置已登出，保存的權杖、金鑰與密文已清除。",
    "token": "GitHub 不接受讀取權杖（錯誤、過期或已撤銷）。",
    "denied": "讀取權杖的權限不足。",
    "missing": "找不到資料包（尚未發布，或權杖看不到該資料庫）。",
    "redirect": "GitHub 要求轉址，基於安全不跟隨。",
    "odd": "GitHub 回應異常。",
    "down": "連不上 GitHub 或服務忙碌，且沒有 24 小時內確認過的密文可用。",
    "key": "解密失敗：金鑰錯誤或內容遭改動。",
    "version": "資料包不是目前支援的版本，請先更新 NAS 再發布。",
    "old": "資料包早於此裝置已接受的版本，拒絕載入。",
    "browser": "瀏覽器不支援或不允許保存（須為 HTTPS，且非無痕模式）。",
}

_HELD, _SEEN, _GONE, _WHY = "remote_held", "remote_seen", "remote_gone", "remote_why"
_COMPONENT = "remote_component"
_JS = Path(__file__).with_name("remote.js").read_text("utf-8")
_HTML = """
<p id="status" role="status">讀取中…</p>
<div id="setup" hidden>
  <label>唯讀權杖（只存在此瀏覽器，不傳給本 APP 的伺服器）
    <input id="token" type="password" autocomplete="off" spellcheck="false"></label>
  <label>解密金鑰（同上）
    <input id="key" type="password" autocomplete="off" spellcheck="false"></label>
  <button id="save" type="button">檢查並保存於此裝置</button>
</div>
<div id="ready" hidden>
  <button id="again" type="button">重新讀取</button>
  <button id="out" type="button">登出並清除此裝置</button>
</div>
"""
_CSS = """
:host, div, label, p, input, button { font-family: var(--st-font); font-size: 1rem;
  color: var(--st-text-color); box-sizing: border-box; }
p { margin: 0 0 .5rem; }
label { display: block; margin-bottom: .5rem; }
input { display: block; width: 100%; max-width: 32rem; }
input, button { min-height: 44px; padding: .25rem .75rem; border-radius: .5rem;
  border: 1px solid var(--st-border-color); background: var(--st-secondary-background-color); }
button { margin: 0 .5rem .5rem 0; cursor: pointer; }
[hidden] { display: none; }
"""


class _Refused(Exception):
    """Message is shown to the user."""


@dataclass(frozen=True)
class _Settings:
    repo: str
    floor: MemoryFloor
    public: bytes


@dataclass(frozen=True)
class _Held:
    bundle: Bundle
    since: float  # monotonic seconds
    late: float | None = None  # when GitHub was last reached, by the browser's account


def _setting(name: str) -> str:
    return os.environ.get(name, "").strip()


def configured() -> bool:
    """True once any setting is there; a missing one is then an error, not "off"."""
    return any(map(_setting, (REPO_ENV_VAR, MIN_TIME_ENV_VAR, VERIFY_KEY_ENV_VAR)))


def minimum_time() -> str:
    return _setting(MIN_TIME_ENV_VAR)


def _secrets_present() -> bool:
    return any(map(_setting, SECRET_NAMES)) or (
        st.secrets.load_if_toml_exists()
        and any(name in st.secrets for name in (*SECRET_NAMES, "auth")))


def _settings() -> _Settings:
    from ..data import bundle, githubstore, reader

    try:
        if _secrets_present():
            raise _Refused(SECRETS_PRESENT)
        repo = _setting(REPO_ENV_VAR)
        githubstore.check_repo_name(repo)
        return _Settings(repo, reader.MemoryFloor(minimum_time()),
                         bundle.parse_verify_key(_setting(VERIFY_KEY_ENV_VAR)))
    except bundle.BundleError as exc:
        raise _Refused(BAD_SETTINGS[type(exc).__name__]) from None


def _drop(why: str = "", gone: str = "") -> None:
    """End this session's access: the bundle and every result computed from its draws."""
    state = st.session_state
    state.pop(_HELD, None)
    state[_SEEN], state[_GONE], state[_WHY] = "", gone, why
    last = state.get("last_result")
    if last and "history" in last[0]:
        del state["last_result"]
    state.pop("backtest_result", None)
    cache = state.get("pass_cache", {})
    for key in [k for k in cache if not k.endswith("}")]:  # settings JSON + data hash
        del cache[key]


def receive(message: object) -> None:
    """One message of the browser, which may hold anything at all."""
    state = st.session_state
    if not isinstance(message, dict):
        return
    if "gone" in message:
        code = message["gone"]
        code = code if isinstance(code, str) and code in GONE else "odd"
        _drop(GONE[code], code)
        return
    late = message.get("late")
    reached = (time.monotonic() - 60 * late
               if type(late) is int and 0 < late <= MAX_LATE else None)
    if "plain" not in message:
        if _HELD in state:
            state[_HELD] = replace(state[_HELD], late=reached)
        return
    from ..data import bundle

    seen = ""
    try:
        settings, text = _settings(), message["plain"]
        if not isinstance(text, str) or len(text) > 4 * (bundle.MAX_PLAIN // 3 + 1):
            raise bundle.BundleError("not a bundle")
        plain = base64.b64decode(text, validate=True)
        seen = plain[:bundle.SIGNATURE_BYTES].hex()
        opened = bundle.open_plain(plain, settings.public, settings.floor.read())
        settings.floor.advance(opened.created_at)  # only now: the signature held
    except _Refused as exc:
        _drop(str(exc))
    except ValueError as exc:  # BundleError and bad base64
        _drop(REFUSALS.get(type(exc).__name__, BAD_BUNDLE))
        state[_SEEN] = seen  # so that the browser does not send it again and again
    else:
        state[_HELD] = _Held(opened, time.monotonic(), reached)
        state[_SEEN], state[_GONE], state[_WHY] = seen, "", ""


def current() -> tuple[Bundle | None, int, str]:
    """(bundle, minutes without contact to GitHub as the browser reports, "") or
    (None, 0, reason to show). The bundle belongs to this session: never cache it."""
    state = st.session_state
    try:
        _settings()
    except _Refused as exc:
        _drop(str(exc))
        return None, 0, str(exc)
    held, now = state.get(_HELD), time.monotonic()
    if held is None or now - held.since >= HOLD_SECONDS:
        why = EXPIRED if held else state.get(_WHY) or WAITING
        seen, gone = ("", "") if held else (state.get(_SEEN, ""), state.get(_GONE, ""))
        _drop(why, gone)
        state[_SEEN] = seen
        return None, 0, why
    return held.bundle, max(1, round((now - held.late) / 60)) if held.late is not None else 0, ""


def _receive() -> None:
    receive(st.session_state[_COMPONENT].get("message"))


def panel() -> None:
    """The component: state, set-up and logout of this device. Mount it once per page,
    before anything that calls current(). It never stops the script."""
    from ..data.blobstore import BUNDLE_NAME
    from ..data.bundle import MAX_BUNDLE

    opened, minutes, why = current()
    try:
        repo = _settings().repo
    except _Refused:
        st.error(why)
        return
    state = st.session_state
    st.components.v2.component("lotto_remote", html=_HTML, css=_CSS, js=_JS)(
        key=_COMPONENT, on_message_change=_receive,
        data={"repo": repo, "file": BUNDLE_NAME, "max": MAX_BUNDLE, "texts": GONE,
              "held": opened is not None, "late": minutes > 0, "seen": state.get(_SEEN, ""),
              "gone": state.get(_GONE, ""), "floor": opened.created_at if opened else ""})

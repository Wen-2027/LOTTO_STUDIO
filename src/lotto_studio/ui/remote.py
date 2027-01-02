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
that `data_cli.py publish` prints. So that none is left with the platform by mistake,
these are refused: a SECRET_NAMES setting in the environment or in any section of the
secrets, an [auth] section, and a secret value that starts like a GitHub token. A token
or key under another name and of another form is not recognised.
"""
from __future__ import annotations

import base64
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import streamlit as st

from .texts import REMOTE_DATA_NOTICE

if TYPE_CHECKING:  # an app without remote data never loads the data modules
    from ..data.bundle import Bundle
    from ..data.reader import MemoryFloor

REPO_ENV_VAR = "LOTTO_STUDIO_BUNDLE_REPO"
MIN_TIME_ENV_VAR = "LOTTO_STUDIO_BUNDLE_MIN_TIME"  # YYYY-MM-DDTHH:MM:SSZ
VERIFY_KEY_ENV_VAR = "LOTTO_STUDIO_BUNDLE_VERIFY_KEY"
SECRET_NAMES = ("LOTTO_BUNDLE_KEY", "LOTTO_STUDIO_BUNDLE_REPO_TOKEN",
                "LOTTO_STUDIO_BUNDLE_WRITE_TOKEN")
TOKEN_PREFIXES = ("github_pat_", "ghp_")  # GitHub tokens, under whatever name
HOLD_SECONDS = 12 * 3600
# T-246: a read may take 60 s (remote.js TIMEOUT), then come decrypting and sending
ANSWER_SECONDS = 90
MAX_LATE = 24 * 60  # minutes

SECRETS_PRESENT = ("部署設定中有權杖、金鑰或登入密鑰，已停用遠端資料。請從 secrets 移除（含各區段內的"
                   f" {'、'.join(SECRET_NAMES)}、[auth] 與任何 GitHub 權杖）；曾放入的權杖與金鑰請更換。")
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
SILENT = (f"超過 {ANSWER_SECONDS} 秒沒有收到瀏覽器的讀取結果。請檢查網路並重新整理；上方出現錯誤框，或「私人資料」"
          "一直停在「讀取中…」時，請更新瀏覽器、關閉內容封鎖器，改用系統瀏覽器的一般（非無痕）視窗。"
          "之後收到結果時本頁會自動更新。")
LOGOUTS = ("logout", "kept", "unmarked")  # the codes remote.js sends for a log-out
GONE = {  # why the browser has nothing to send; also why remote.js did not save
    "setup": "此裝置尚未設定唯讀權杖與金鑰。",
    "logout": "此裝置已登出，本次連線的資料已清除。",
    "kept": "此裝置已登出，但保存的權杖、金鑰與密文未能清除；不會再自動載入。",
    "unmarked": "此裝置已登出，但保存的權杖、金鑰與密文未能清除，也無法記下已登出。",
    "token": "GitHub 不接受讀取權杖（錯誤、過期或已撤銷）。",
    "denied": "讀取權杖的權限不足。",
    "missing": "找不到資料包（尚未發布，或權杖看不到該資料庫）。",
    "redirect": "GitHub 要求轉址，基於安全不跟隨。",
    "odd": "GitHub 回應異常。",
    "down": "連不上 GitHub 或服務忙碌，且沒有 24 小時內確認過的密文可用。",
    "key": "解密失敗：金鑰錯誤或內容遭改動。",
    "version": "資料包不是目前支援的版本。",
    "old": "資料包早於此裝置已接受的版本，拒絕載入。",
    "browser": "瀏覽器不支援或不允許保存（須為 HTTPS，且非無痕模式）。",
}
NEXT = {  # shown by the component: what it means in a word, and what to do. The page gives
    # the reason (GONE, REFUSALS), so neither repeats the other.
    "setup": ("此裝置尚未設定。", "在下方貼上唯讀權杖與金鑰。以前設定過卻看到這行，可能是換了瀏覽器："
              "有些 APP 內開啟的網頁與系統瀏覽器分開保存，請固定用同一個瀏覽器、不用無痕模式開啟。"),
    "logout": ("此裝置已登出。", "要再使用，請重新貼上權杖與金鑰。"),
    "kept": ("登出後仍有內容留在此裝置。", "請按「管理」中的「登出並清除此裝置」再清除一次；仍失敗時，"
             "請用瀏覽器清除本網站的資料。"),
    "unmarked": ("登出未完成。", "權杖與金鑰還在此瀏覽器，重新整理後可能再次載入。請現在就用瀏覽器清除"
                 "本網站的資料。"),
    "token": ("權杖無效。", "請到 GitHub 產生新的唯讀權杖，連同金鑰貼在下方並保存。"),
    "denied": ("權杖權限不足。", "請到 GitHub 確認這把權杖選了存放資料包的私人庫，且 Contents 權限為"
               " Read-only；或在下方改貼新的唯讀權杖與金鑰。"),
    "missing": ("沒有資料包可讀。", "請先在 NAS 執行發布；已發布過的話，請到 GitHub 確認權杖選到的"
                "是存放資料包的私人庫。"),
    "redirect": ("已停止讀取。", f"資料庫可能已改名或搬移，請核對部署設定的資料庫名稱（{REPO_ENV_VAR}）。"),
    "odd": ("這次讀取失敗。", "請稍後再試；持續發生時，請查看 GitHub 服務狀態，並在 NAS 重新發布。"),
    "down": ("暫時讀不到資料。", "請檢查網路。此頁開著時每分鐘會自動再試，不必重新設定。"),
    "key": ("解不開資料包。", "請確認金鑰與 NAS 使用的是同一把，再連同唯讀權杖貼在下方並保存。"
            "金鑰確定無誤時，資料包可能已損壞或遭改動，請在 NAS 重新發布。"),
    "version": ("資料包版本不符。", "請先更新 NAS 程式再重新發布；NAS 已是新版時，請更新本 APP。"),
    "old": ("已擋下較舊的資料包。", "請在 NAS 重新發布。若您沒有放回舊檔，請檢查私人庫的提交紀錄；"
            "有不明變更時，請撤銷並更換權杖。"),
    "browser": ("這個瀏覽器視窗無法使用。", "請以 HTTPS 網址在一般（非無痕）視窗開啟，允許本網站保存資料，"
                "再重新整理。"),
    "BadSignature": ("伺服器已拒絕這份資料包。", f"請核對部署設定的驗證公鑰（{VERIFY_KEY_ENV_VAR}）與 NAS"
                     " 發布結果的 verify_key 是否相同。相同卻仍出現時，資料包可能遭改動：請撤銷並更換"
                     "權杖與金鑰，再由 NAS 重新發布。"),
    "StaleBundle": ("伺服器已拒絕這份資料包。", "請先按「重新讀取」；仍出現時，請在 NAS 重新發布，並核對部署設定的"
                    f"最低時間（{MIN_TIME_ENV_VAR}）是否晚於發布時間。"),
    "FutureBundle": ("伺服器已拒絕這份資料包。", "請校正 NAS 的系統時間，再重新發布。"),
    "BadBundle": ("伺服器已拒絕這份資料包。", "請更新 NAS 程式再重新發布；仍出現時，請確認本 APP 與 NAS"
                  " 是同一版本。"),
}
SAVE_DOWN = "請檢查網路，再貼一次權杖與金鑰並保存。"  # nothing retries a failed save

UNPROVEN = ("唯讀未能由探測確認。請到 GitHub 核對這把權杖的 Contents 權限為 Read-only；若貼的是 NAS 的"
            "寫入權杖，請登出此裝置，並撤銷、更換該權杖。")

_HELD, _SEEN, _GONE, _WHY = "remote_held", "remote_seen", "remote_gone", "remote_why"
_SINCE = "remote_since"  # monotonic seconds: when the wait for the browser began
_COMPONENT = "remote_component"
_JS = Path(__file__).with_name("remote.js").read_text("utf-8")
_HTML = f"""
<section id="box" data-state="wait" aria-label="私人開獎資料">
  <div id="line">
    <strong>私人資料</strong>
    <p id="status" role="status">讀取中…</p>
    <p id="next" role="status"></p>
    <p id="unproven" role="status" hidden>{UNPROVEN}</p>
    <details id="ready" hidden>
      <summary>管理</summary>
      <button id="again" type="button">重新讀取</button>
      <button id="out" type="button">登出並清除此裝置</button>
      <p class="hint" id="wrote" role="status"></p>
      <p class="hint" id="readback" role="status"></p>
      <p class="hint" id="persisted" role="status"></p>
      <p class="hint" id="mark" role="status"></p>
    </details>
  </div>
  <div id="setup" hidden>
    <p class="about">{REMOTE_DATA_NOTICE}</p>
    <ul class="about">
      <li>權杖與金鑰只存在這台裝置的瀏覽器，不會送到本 APP 的伺服器。</li>
      <li>解密後的開獎資料會送到伺服器核對與計算，只留在本次連線的記憶體。</li>
      <li>本頁的程式碼由平台送出，技術上讀得到這裡填的內容；瀏覽器也會把設定留在這台裝置的檔案裡，沒有另外加密，所以只在自己的裝置使用。</li>
      <li>換裝置或清除網站資料後，要重新設定。</li>
    </ul>
    <label for="token">唯讀權杖</label>
    <p class="hint" id="token-hint">以 github_pat_ 開頭。只貼唯讀權杖，不要貼 NAS 的寫入權杖。</p>
    <input id="token" type="password" autocomplete="off" spellcheck="false"
      aria-describedby="token-hint">
    <label for="key">解密金鑰</label>
    <p class="hint" id="key-hint">與 NAS 發布時使用的金鑰相同。</p>
    <input id="key" type="password" autocomplete="off" spellcheck="false"
      aria-describedby="key-hint">
    <button id="save" type="button">檢查並保存於此裝置</button>
    <p id="saved" role="status"></p>
  </div>
</section>
"""
_CSS = """
:host, section, div, details, summary, ul, li, label, p, strong, input, button {
  font-family: var(--st-font); font-size: 1rem; line-height: 1.5;
  color: var(--st-text-color); box-sizing: border-box; }
#box { border-left: 4px solid var(--st-border-color); padding: 0 .25rem 0 .75rem;
  overflow-wrap: anywhere; }
#box[data-state="ok"] { border-color: var(--st-green-color); }
#box[data-state="late"] { border-color: var(--st-yellow-color); }
#box[data-state="bad"] { border-color: var(--st-red-color); }
#line { display: flex; flex-wrap: wrap; align-items: flex-start; gap: 0 .75rem; min-height: 44px; }
#line > strong, #status { padding: calc(22px - .75rem) 0; }
p { margin: 0; }
p:empty, [hidden], [data-state="bad"] .about { display: none; }
#next, #unproven { flex-basis: 100%; }
#setup { max-width: 44rem; padding-bottom: .25rem; }
ul { margin: .5rem 0; padding-left: 1.25rem; }
label { display: block; margin-top: .75rem; font-weight: 600; }
.hint { font-size: .875rem; }
input { display: block; width: 100%; max-width: 32rem; margin-top: .25rem; }
input, button, summary { min-height: 44px; padding: .25rem .75rem; border-radius: .5rem; }
input, button { border: 1px solid var(--st-border-color);
  border-color: color-mix(in srgb, var(--st-text-color) 55%, transparent);
  background: var(--st-secondary-background-color); }
button { margin: .25rem .5rem .25rem 0; }
button, summary { cursor: pointer; }
#save { margin: .75rem 0; border: 2px solid var(--st-primary-color); font-weight: 600; }
#save:disabled { opacity: .6; cursor: default; }
summary { display: list-item; list-style-position: inside; padding: calc(22px - .75rem) 0;
  text-decoration: underline; }
:focus-visible { outline: 3px solid var(--st-primary-color); outline-offset: 2px; }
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


def _holds_secret(value: object) -> bool:
    """A secret's name or a GitHub token, however deep. Nothing found is kept or shown."""
    if isinstance(value, str):
        return value.strip().startswith(TOKEN_PREFIXES)
    if isinstance(value, Mapping):
        return any(name in (*SECRET_NAMES, "auth") or _holds_secret(item)
                   for name, item in value.items())
    return isinstance(value, (list, tuple)) and any(map(_holds_secret, value))


def _secrets_present() -> bool:
    return any(map(_setting, SECRET_NAMES)) or (
        st.secrets.load_if_toml_exists() and _holds_secret(st.secrets))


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
    """End this session's access: the bundle and every result computed from its draws.

    "backtest_runs" stays on purpose: it counts the settings compared in this session
    (settings and period numbers, no drawn number), and clearing it would loosen the
    back-test's multiple-comparison threshold.
    Records the user saved themselves also stay, with the previous draw used (SPEC: saved
    together so a result can be reproduced)."""
    state = st.session_state
    state.pop(_HELD, None)
    state[_SEEN], state[_GONE], state[_WHY] = "", gone, why
    last = state.get("last_result")
    if last and "history" in last[0]:
        del state["last_result"]
    state.pop("backtest_result", None)
    state.pop("backtest_batch", None)  # backtest_view.LONG_RUNS: tickets and hits per period
    state.pop("research_state", None)  # research_view.STATE: it holds the draws themselves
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
        if code in LOGOUTS:  # the copy kept in this browser goes with the log-out
            from . import device_store
            device_store.forget()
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
        if why not in (WAITING, EXPIRED):
            state.pop(_SINCE, None)
        elif now - state.setdefault(_SINCE, now) >= ANSWER_SECONDS:
            why = SILENT  # no longer "loading"; a message that still comes is received as ever
        return None, 0, why
    state.pop(_SINCE, None)
    return held.bundle, max(1, round((now - held.late) / 60)) if held.late is not None else 0, ""


def _receive() -> None:
    receive(st.session_state[_COMPONENT].get("message"))


def _refused(why: str) -> tuple[str, str]:
    """What the component says when the server turned the bundle down for this reason."""
    return NEXT[next((name for name, text in REFUSALS.items() if text == why), "BadBundle")]


@st.fragment(run_every=10)
def _watch() -> None:
    """Redraws the page once the wait is over: a script that never runs sends nothing."""
    if current()[2] == SILENT:
        st.rerun()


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
              "next": NEXT, "saveDown": SAVE_DOWN, "refused": _refused(why),
              "stale": why == REFUSALS["StaleBundle"],
              "held": opened is not None, "late": minutes > 0, "seen": state.get(_SEEN, ""),
              "gone": state.get(_GONE, ""), "floor": opened.created_at if opened else ""})
    if why in (WAITING, EXPIRED):
        _watch()

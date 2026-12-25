"""Owner check for REMOTE private data only (T-75); the rest of the app stays open.

Default deny: anything missing, unexpected or failing means "not the owner".
Guards the encrypted bundle that local_data loads (T-81).

Settings, kept in the deployment's secrets and never in the repository:
  [auth]   the settings st.login() needs (OpenID Connect)
  [owner]  emails = ["<owner address>"]

Behaviour relied on, read in the installed Streamlit 1.69 source: st.user has no
``is_logged_in`` unless authentication is configured; its values come from a
signed cookie, but headers named in server.trustedUserHeaders override them, so
any such setting denies; token expiry is not checked by Streamlit. Nor is ``exp``
checked here: instead the ID token's ``iat`` may be at most MAX_LOGIN_AGE old.
"""
from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

import streamlit as st

MAX_LOGIN_AGE = 12 * 60 * 60  # seconds
CLOCK_SKEW = 60  # seconds an ``iat`` may lie ahead of this machine's clock

NOT_CONFIGURED = "尚未完成擁有者登入設定，不載入遠端資料。"
NOT_LOGGED_IN = "遠端資料僅限擁有者，請先登入。"
UNVERIFIED = "此帳號的電子郵件未經身分提供者驗證，不載入遠端資料。"
NOT_OWNER = "此帳號不在擁有者名單，不載入遠端資料。"
STALE_LOGIN = "登入已超過 12 小時或無法確認登入時間，不載入遠端資料；請登出後重新登入。"
LOGIN_FAILED = "無法啟動登入，請檢查部署的登入設定。"


def denial(user: Mapping[str, Any], secrets: Mapping[str, Any], trusted_headers: object,
           now: float | None = None) -> str:
    """"" only for the verified, listed owner; otherwise the reason to show."""
    try:
        auth, listed = secrets["auth"], secrets["owner"]["emails"]
        # a plain string would turn "is listed" into a substring test
        if not (isinstance(auth, Mapping) and auth and isinstance(listed, list) and listed
                and all(isinstance(e, str) and e.isascii() and "@" in e for e in listed)):
            return NOT_CONFIGURED
        if trusted_headers:
            return NOT_CONFIGURED
        if user.get("is_logged_in") is not True:
            return NOT_LOGGED_IN
        if user.get("email_verified") is not True:
            return UNVERIFIED
        email = user.get("email")
        # ASCII first: case folding of other letters can make two addresses equal
        if not (isinstance(email, str) and email.isascii()
                and email.lower() in {e.lower() for e in listed}):
            return NOT_OWNER
        iat, now = user.get("iat"), time.time() if now is None else now
        # type(), because a bool is an int; NaN and infinities fail the range test
        if not (type(iat) in (int, float)
                and now - MAX_LOGIN_AGE <= iat <= now + CLOCK_SKEW):
            return STALE_LOGIN
        return ""
    except Exception:  # boundary: no secrets file, wrong shapes, unknown errors
        return NOT_CONFIGURED


OTHER_TABS = "登出只結束目前分頁；先前開啟的其他分頁請關閉或重新整理。"


def reason() -> str:
    try:
        return denial(st.user, st.secrets, st.get_option("server.trustedUserHeaders"))
    except Exception:
        return NOT_CONFIGURED


def panel() -> bool:
    """True for the owner, with a logout button. Otherwise show why, with a login or
    logout button.

    Callers must load remote data only when this returns True. It never stops
    the script, so everything outside that branch keeps working for everyone.
    """
    why = reason()
    if not why:
        if not st.button("登出", key="owner_logout"):
            # the login belongs to each open tab: logging out here ends only this one
            st.caption(OTHER_TABS)
            return True
        st.logout()  # empties st.user, so the rest of this run is denied as well
        return False
    st.info(why)
    if why == NOT_LOGGED_IN:
        if st.button("登入", key="owner_login"):
            try:
                st.login()
            except Exception:  # details may name settings; keep them off the page
                st.error(LOGIN_FAILED)
    elif why in (UNVERIFIED, NOT_OWNER, STALE_LOGIN) and st.button("登出", key="owner_logout"):
        st.logout()
    return False

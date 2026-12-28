"""Owner check in front of the server-side data path (T-130, T-132). NOT enabled.

deploy_data.py would hand draw data to whoever has the page open, so it reads and shows
nothing unless refusal() says the visitor is the Owner. ENABLED is False: every call is
refused before any setting or identity is looked at. Turning it on changes a trust
boundary and needs D2 (deploy/cloud/README.md, T-128). It also needs [auth] in the
platform's secrets, Authlib in requirements.txt and a log-in button; none of them exists.

Once enabled: both settings are there; server.trustedUserHeaders is unset (a header would
override the identity); st.user is logged in; iss and sub equal the settings; the log-in
is not older than MAX_AGE_SECONDS. Anything else, and any error, is refused. The platform's
private viewer list stays as the other door.
"""
from __future__ import annotations

import time

import streamlit as st

ENABLED = False
SETTINGS = ("LOTTO_STUDIO_OWNER_ISS", "LOTTO_STUDIO_OWNER_SUB")  # platform secrets, not in git
MAX_AGE_SECONDS = 7 * 86400
CLOCK_SKEW_SECONDS = 300
NOT_ENABLED = "Owner 驗證未啟用：這條伺服器端資料路徑不讀取、不顯示任何資料。"
INCOMPLETE = "Owner 驗證設定不完整或不安全，未讀取任何資料。"
NOT_OWNER = "未通過 Owner 驗證，未讀取任何資料。"


def refusal() -> str:
    """"" for the verified Owner only, else why nothing may be read. Never raises."""
    if ENABLED is not True:
        return NOT_ENABLED
    try:
        from .deploy_data import _secret

        wanted = [_secret(name) for name in SETTINGS]
        if st.get_option("server.trustedUserHeaders") or not all(wanted):
            return INCOMPLETE
        user = st.user.to_dict()
        age = time.time() - user["iat"]
        if (user.get("is_logged_in") is True and [user.get("iss"), user.get("sub")] == wanted
                and -CLOCK_SKEW_SECONDS <= age <= MAX_AGE_SECONDS):
            return ""
    except Exception:  # boundary: what cannot be checked is refused
        pass
    return NOT_OWNER

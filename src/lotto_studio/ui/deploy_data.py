"""Signed draw data the app gets without the visitor typing anything (D-094, D-097, D-101).

The NAS writes one file, signed but not encrypted, into a private repository. Either
that file is part of the deployment itself, or the app reads it with a token that may
only read that repository, set in the platform's secrets. Either way a visitor types
nothing. The platform's private viewer list is not enough of a door by itself, so nothing
is read unless owner_gate also verifies the visitor as the Owner (T-132). That check is
not enabled: this path currently reads and shows nothing. The public repository never
carries private_data/. The app never holds the bundle key: it cannot sign or decrypt.

The signature and every content check run here (bundle.open_deploy). The public key is
in the same file, so they find damage; who may write the file decides where it is from.
A fetched file is kept for this session only, for TTL_SECONDS, in memory: a withdrawn
token stops the data within that time, and nothing old is shown after a failed read.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING

import streamlit as st

from . import owner_gate

if TYPE_CHECKING:
    from ..data.bundle import Bundle

FILE = Path(__file__).resolve().parents[3] / "private_data" / "draws.signed"
FLOOR = "2026-12-01T00:00:00Z"  # no bundle of an authorised transfer is older
# the two settings, by name: owner/name of the private repository, and a read-only token
# that may see that repository only
SETTINGS = ("LOTTO_STUDIO_APP_REPO", "LOTTO_STUDIO_APP_TOKEN")
TTL_SECONDS = 600
RETRY_SECONDS = 60  # a failed read is not asked again on every rerun
KEPT = "deploy_bundle"
UNREADABLE = "部署內的資料讀取或驗證失敗，未載入。"
BAD_SETTINGS = "APP 的私人資料設定不完整或格式不符，未載入。"
REFUSED = "讀取權杖被拒（到期、撤銷或沒有權限），未載入。請更換權杖。"
UNREACHABLE = "目前讀不到私人資料庫，稍後再試。"
MISSING = "私人資料庫裡讀不到資料檔（尚未寫入，或權杖看不到這個庫）。"


def _secret(name: str) -> str:
    try:
        value = st.secrets[name] if st.secrets.load_if_toml_exists() else ""
    except Exception:  # absent, or a secrets file that cannot be parsed
        return ""
    return value.strip() if isinstance(value, str) else ""


def forget() -> None:
    """Drop what this session fetched, and every result computed from it."""
    from . import remote

    kept = st.session_state.pop(KEPT, None)
    if kept is not None and kept[1] is not None:
        remote._drop()


def configured() -> bool:
    """Half a setting counts, so that it is reported instead of silently ignored."""
    present = FILE.is_file() or any(map(_secret, SETTINGS))
    if not present:  # settings removed while the session lives: its data goes with them
        forget()
    return present


def _read() -> tuple[Bundle | None, str]:
    from ..data import bundle, githubstore

    try:
        data = githubstore.GitHubReader(*map(_secret, SETTINGS)).get()
        if data is None:
            return None, MISSING
        return bundle.open_deploy(data, FLOOR), ""
    except (githubstore.BadRepoName, githubstore.BadCredential):
        return None, BAD_SETTINGS
    except githubstore.StoreRefused:
        return None, REFUSED
    except githubstore.StoreError:
        return None, UNREACHABLE
    except Exception:  # a damaged or foreign file
        return None, UNREADABLE


def _fetched() -> tuple[Bundle | None, str]:
    from . import remote

    kept = st.session_state.get(KEPT)  # (when, bundle or None, reason)
    if kept is not None:
        age = time.monotonic() - kept[0]
        if age < (TTL_SECONDS if kept[1] is not None else RETRY_SECONDS):
            return kept[1], kept[2]
    opened, problem = _read()
    if opened is None and kept is not None and kept[1] is not None:  # access ended
        remote._drop()
    st.session_state[KEPT] = (time.monotonic(), opened, problem)
    return opened, problem


def current() -> tuple[Bundle | None, str]:
    """(bundle, "") or (None, reason to show). Never raises."""
    from ..data import bundle
    from . import remote

    why = owner_gate.refusal()  # before the file, the token and whatever was kept
    if why:
        st.session_state.pop(KEPT, None)
        remote._drop()
        return None, why
    try:
        if not FILE.is_file():
            return _fetched()
        if FILE.stat().st_size > bundle.MAX_BUNDLE:
            return None, UNREADABLE
        return bundle.open_deploy(FILE.read_bytes(), FLOOR), ""
    except Exception:  # boundary: a damaged private file must never reach the page
        return None, UNREADABLE

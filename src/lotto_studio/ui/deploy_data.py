"""Draw data that sits beside the app in its private deployment (D-094).

The deployment is a private repository that deploy/cloud/build.py fills: the app's code
and the NAS's signed bundle, already decrypted. The app therefore holds no token and no
key, and a visitor types nothing: who may see the data is decided by the platform's
private viewer list alone, so this deployment must never be made public. The public
repository never carries private_data/.

The signature and every content check still run here (bundle.open_plain). The bundle is
read again on every call and kept nowhere else.
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..data.bundle import Bundle

DIR = Path(__file__).resolve().parents[3] / "private_data"
BUNDLE, VERIFY_KEY = "bundle.signed", "verify_key"
FLOOR = "2026-12-01T00:00:00Z"  # no bundle of an authorised transfer is older
UNREADABLE = "部署內的資料讀取或驗證失敗，未載入。"


def configured() -> bool:
    return (DIR / BUNDLE).is_file()


def current() -> tuple[Bundle | None, str]:
    """(bundle, "") or (None, reason to show). Never raises."""
    from ..data import bundle

    try:
        path = DIR / BUNDLE
        if path.stat().st_size > bundle.MAX_PLAIN:
            return None, UNREADABLE
        public = bundle.parse_verify_key((DIR / VERIFY_KEY).read_text("ascii").strip())
        return bundle.open_plain(path.read_bytes(), public, FLOOR), ""
    except Exception:  # boundary: a damaged private file must never reach the page
        return None, UNREADABLE

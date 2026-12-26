"""Draw data that sits beside the app in its private deployment (D-094, D-097).

The deployment is a private repository of an isolated account: the public app code, and
one data file that the NAS writes there, signed but not encrypted. The app therefore
holds no token and no key, and a visitor types nothing: who may see the data is decided
by the platform's private viewer list alone, so this deployment must never be made
public. The public repository never carries private_data/.

The signature and every content check run here (bundle.open_deploy). The public key is
in the same file, so they find damage; who may write the file decides where it is from.
It is read again on every call and kept nowhere else.
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..data.bundle import Bundle

FILE = Path(__file__).resolve().parents[3] / "private_data" / "draws.signed"
FLOOR = "2026-12-01T00:00:00Z"  # no bundle of an authorised transfer is older
UNREADABLE = "部署內的資料讀取或驗證失敗，未載入。"


def configured() -> bool:
    return FILE.is_file()


def current() -> tuple[Bundle | None, str]:
    """(bundle, "") or (None, reason to show). Never raises."""
    from ..data import bundle

    try:
        if FILE.stat().st_size > bundle.MAX_BUNDLE:
            return None, UNREADABLE
        return bundle.open_deploy(FILE.read_bytes(), FLOOR), ""
    except Exception:  # boundary: a damaged private file must never reach the page
        return None, UNREADABLE

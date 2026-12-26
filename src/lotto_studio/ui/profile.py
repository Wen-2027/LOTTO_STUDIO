"""Personal settings file: build and strictly validate. No Streamlit, no file I/O.

The file holds settings only (never tickets, records or history) and is validated
with the same contract as a generation request. The server keeps no copy.
"""
from __future__ import annotations

import json
from typing import Any, Mapping, Sequence

from ..domain.models import Request, RequestError, parse_request
from .limits import ticket_cap
from .messages import translate

SCHEMA = "lotto-studio/profile"
VERSION = 1
MANUAL_VERSION = 2   # written only when numbers are included or excluded
MAX_BYTES = 100_000
_SETTINGS = ("game", "mode", "m", "h4_disjoint", "h6_second_disjoint", "conditions")
_REQUIRED = frozenset({"schema", "version", *_SETTINGS})
_ALLOWED = _REQUIRED | {"relax_order"}
_MANUAL = ("include", "exclude", "include_second", "exclude_second", "include_scope")


class ProfileError(ValueError):
    """Message is shown to the user."""


def build_profile(game: str, mode: str, m: int, h4: bool, h6: bool,
                  conditions: Mapping[str, Any], relax_order: Sequence[str],
                  manual: Mapping[str, Any] | None = None) -> str:
    return json.dumps({
        "schema": SCHEMA, "version": MANUAL_VERSION if manual else VERSION,
        "game": game, "mode": mode, "m": m,
        "h4_disjoint": h4, "h6_second_disjoint": h6, "conditions": dict(conditions),
        "relax_order": list(relax_order), **(manual or {}),
    }, ensure_ascii=False, indent=1)


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ProfileError("檔案含有重複的鍵名")
    return out


def parse_profile(data: bytes) -> Request:
    """Validated settings as a Request (omitted conditions take their defaults)."""
    if len(data) > MAX_BYTES:
        raise ProfileError("檔案超過 100 KB 上限")
    try:
        raw = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique)
    except ProfileError:
        raise
    except UnicodeDecodeError as exc:
        raise ProfileError("檔案不是 UTF-8 文字") from exc
    except (ValueError, RecursionError) as exc:
        raise ProfileError("不是有效的 JSON") from exc
    if not isinstance(raw, dict) or raw.get("schema") != SCHEMA:
        raise ProfileError("不是本工具的個人設定檔")
    version = raw.get("version")
    if type(version) is not int or version not in (VERSION, MANUAL_VERSION):
        raise ProfileError("設定檔版本不支援")
    manual = _MANUAL if version == MANUAL_VERSION else ()
    if set(raw) - _ALLOWED - set(manual):
        raise ProfileError("設定檔含有不接受的欄位")
    if _REQUIRED - set(raw):
        raise ProfileError("設定檔缺少欄位：" + "、".join(sorted(_REQUIRED - set(raw))))
    payload = {key: raw[key] for key in (*_SETTINGS, "relax_order", *manual) if key in raw}
    try:
        request = parse_request(payload)
    except RequestError as exc:
        raise ProfileError(translate(str(exc))) from exc
    except (ValueError, TypeError, OverflowError, RecursionError) as exc:
        raise ProfileError("設定內容格式不符") from exc
    cap = ticket_cap(request.game, request.h4_disjoint, request.h6_second_disjoint)
    if request.m > cap:
        raise ProfileError(f"注數 {request.m} 超過此開關設定的上限 {cap}")
    return request

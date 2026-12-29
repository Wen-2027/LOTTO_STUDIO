"""The condition tests' totals as a file the user keeps, to go on in a later session (T-83;
ARCHITECTURE 6.9). Nothing is written by the server: cloud disks do not last.

The file holds totals only, no draw: per condition the log products, their peaks and three
counts. It is bound to the history it covers (number of periods and SHA-256 of them, segment
by segment) and to the code and numpy version that computed it. A history that only grew, in
its last covered segment or by later segments, is accepted; any change to the covered periods
(a row corrected, a gap filled, another start) or to the code refuses the file, and
everything is counted again.

The checksum catches damage, not intent: the app holds no secret to sign with (D-094). A
file edited on purpose can show its editor other ratings; it switches nothing on.

The exclusion rules have their own totals file, not offered by any page yet:
exclusion_state.py (their per-period masks give away draws, D-081, and are never written).

Size O(conditions). Loading is O(periods), to hash the covered ones.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from ..domain.models import Draw, history_hash
from .condition_ratio import PHIS, Kept

KIND, VERSION = "lotto-research-state", 2
MAX_BYTES = 20_000
FIELDS = {"kind", "version", "game", "code", "segments", "totals", "checksum"}
RECORD = {"totals", "peak", "worst", "triggers", "hits", "base"}


class Rejected(ValueError):
    """The message is shown to the user; it quotes nothing from the file."""


def code_digest() -> str:
    """Changes with numpy or any source file the totals come from."""
    root = Path(__file__).resolve().parents[1]
    files = [*root.glob("domain/*.py"), *root.glob("engine/*.py"), Path(__file__).resolve(),
             root / "backtest" / "condition_ratio.py", root / "backtest" / "exclusion.py"]
    out = hashlib.sha256(np.__version__.encode())
    for path in sorted(files):
        out.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes())
    return out.hexdigest()


def _checksum(body: dict[str, Any]) -> str:
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(text.encode()).hexdigest()


def dump(game: str, kept: Kept) -> bytes:
    """The file for what condition_ratio.go_on returned."""
    parts, totals = kept
    body = {"kind": KIND, "version": VERSION, "game": game, "code": code_digest(),
            "segments": [[len(part), history_hash(part)] for part in parts], "totals": totals}
    return json.dumps({**body, "checksum": _checksum(body)}, sort_keys=True,
                      allow_nan=False).encode()


def _need(holds: bool, why: str = "內容不符格式") -> None:
    if not holds:
        raise Rejected(why)


def _number(value: Any) -> bool:
    return type(value) is float and math.isfinite(value)  # a huge int cannot overflow


def _record(cid: str, record: Any, periods: int) -> None:
    _need(isinstance(record, dict) and set(record) == RECORD)
    sums = record["totals"]
    _need(isinstance(sums, list) and len(sums) == (1 if cid == "S01" else len(PHIS)))
    _need(all(map(_number, [*sums, record["peak"], record["worst"], record["base"]])))
    hits, triggers = record["hits"], record["triggers"]
    _need(type(hits) is int and type(triggers) is int and 0 <= hits <= triggers <= periods)
    _need(record["peak"] >= 0 and record["worst"] >= 0 and 0 <= record["base"] <= triggers)


def _covered(segments: Any, parts: Sequence[Sequence[Draw]]) -> tuple[tuple[Draw, ...], ...]:
    """The periods the file counted, if they are still the beginning of `parts`: the same
    segments, each unchanged, only the last covered one possibly grown since."""
    _need(isinstance(segments, list) and all(
        isinstance(s, list) and len(s) == 2 and type(s[0]) is int and s[0] >= 0
        and isinstance(s[1], str) for s in segments))
    changed = "歷史資料與產生進度檔時不同（不只是新增期別），需重新計算"
    _need(len(segments) <= len(parts), changed)
    out = []
    for i, ((length, digest), part) in enumerate(zip(segments, parts)):
        covered = tuple(part[:length])
        _need(len(covered) == length and (i + 1 == len(segments) or len(part) == length)
              and digest == history_hash(covered), changed)
        out.append(covered)
    return tuple(out)


def load(blob: bytes, game: str, ids: Sequence[str],
         parts: Sequence[Sequence[Draw]]) -> Kept:
    """What condition_ratio.go_on can go on from, given the whole history as its verified
    segments. Raises Rejected, and nothing else, for a file that is damaged or does not
    belong to this game, code and history."""
    _need(len(blob) <= MAX_BYTES, "檔案過大")
    try:
        stored = json.loads(blob.decode("utf-8"))
        _need(isinstance(stored, dict))
        version = stored.get("version")  # before the fields: an older version had others
        _need(not (stored.get("kind") == KIND and type(version) is int and 0 < version < VERSION),
              "這是舊版本產生的研究進度檔，需重新計算")
        _need(set(stored) == FIELDS)
        checksum = stored.pop("checksum")
        _need(stored["kind"] == KIND and type(stored["version"]) is int
              and stored["version"] == VERSION, "不是本版本的研究進度檔")
        _need(checksum == _checksum(stored), "檔案已損壞或被改動")
    except Rejected:
        raise
    except (ValueError, RecursionError):  # bad bytes, bad JSON, NaN or Infinity
        raise Rejected("無法讀取") from None
    _need(stored["game"] == game, "彩種不同")
    _need(stored["code"] == code_digest(), "計算程式已更新，需重新計算")
    covered, totals = _covered(stored["segments"], parts), stored["totals"]
    periods = sum(map(len, covered))
    _need(isinstance(totals, dict) and set(totals) == set(ids))
    for cid, record in totals.items():
        _record(cid, record, periods)
    return covered, totals

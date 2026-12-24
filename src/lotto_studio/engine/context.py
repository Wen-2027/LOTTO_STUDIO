"""History-derived quantities needed by the conditions (D-025)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

import numpy as np

from ..domain.conditions import S06_FULL_HISTORY, Condition
from ..domain.models import Request

S06_MIN_FULL_PERIODS = 20   # periods needed when S06 uses the full history
S07_MIN_PERIODS = 50
NO_PREVIOUS = "previous draw missing"


@dataclass
class Context:
    """Number categories are boolean arrays indexed by number (index 0 unused)."""
    n: int
    neighbours: np.ndarray               # within r of the previous draw, previous excluded
    previous: np.ndarray
    hot: np.ndarray
    cold: np.ndarray
    missing: np.ndarray                  # gap >= theta
    never_seen: tuple[int, ...]
    pair_counts: np.ndarray | None       # co-occurrence matrix, last W periods


def data_gaps(request: Request) -> dict[str, str]:
    """Enabled conditions that cannot be evaluated: {condition ID: reason}."""
    conds, have = request.conditions, len(request.history)
    gaps = {cid: NO_PREVIOUS for cid in ("S01", "S14")
            if conds[cid].enabled and request.previous_main is None}
    needs: dict[str, int] = {}
    if conds["S06"].enabled:
        window = int(conds["S06"].params["W"])
        needs["S06"] = S06_MIN_FULL_PERIODS if window == S06_FULL_HISTORY else window
    if conds["S07"].enabled:
        needs["S07"] = max(S07_MIN_PERIODS, int(conds["S07"].params["theta"]))
    if conds["S13"].enabled:
        needs["S13"] = int(conds["S13"].params["W"])
    gaps.update((cid, f"needs {need} periods of history, got {have}")
                for cid, need in needs.items() if have < need)
    return dict(sorted(gaps.items()))


def gap_message(cid: str, reason: str) -> str:
    if reason == NO_PREVIOUS:
        return f"{cid}: {reason} (enter previous_draw or disable {cid})"
    return f"{cid}: {reason}"


def _flags(n: int, numbers: object) -> np.ndarray:
    out = np.zeros(n + 1, dtype=bool)
    out[list(numbers)] = True  # type: ignore[call-overload]
    return out


def _incidence(request: Request) -> np.ndarray:
    """periods x (n+1) matrix, 1 where the number was drawn."""
    matrix = np.zeros((len(request.history), request.game.n + 1), dtype=np.int32)
    if request.history:
        mains = np.array([d.main for d in request.history], dtype=np.intp)
        matrix[np.arange(len(mains))[:, None], mains] = 1
    return matrix


def build_context(request: Request, conditions: Mapping[str, Condition] | None = None) -> Context:
    """`conditions` are the ones to evaluate: those lacking data already switched off."""
    n, total = request.game.n, len(request.history)
    conds = request.conditions if conditions is None else conditions
    previous = request.previous_main or ()
    r = int(conds["S01"].params["r"])
    neighbours = [x for x in range(1, n + 1)
                  if x not in previous and any(1 <= abs(x - d) <= r for d in previous)]

    incidence = _incidence(request)
    seen = incidence.any(axis=0)
    if total:
        gap = np.where(seen, incidence[::-1].argmax(axis=0), total)
    else:
        gap = np.zeros(n + 1, dtype=np.intp)

    hot: list[int] = []
    cold: list[int] = []
    if conds["S06"].enabled:
        p = conds["S06"].params
        window = int(p["W"])
        recent = incidence if window == S06_FULL_HISTORY else incidence[-window:]
        freq = recent.sum(axis=0)
        numbers = np.arange(1, n + 1)
        # lexsort: last key is primary -> count desc, then recency, then number asc
        order = numbers[np.lexsort((numbers, gap[1:], -freq[1:]))]
        hot, cold = order[:int(p["hot_n"])].tolist(), order[-int(p["cold_n"]):].tolist()

    pairs = None
    if conds["S13"].enabled:
        recent = incidence[-int(conds["S13"].params["W"]):]
        pairs = recent.T @ recent

    theta = int(conds["S07"].params["theta"])
    missing = gap >= theta
    missing[0] = False
    never = tuple(int(x) for x in range(1, n + 1) if not seen[x]) if total else ()
    return Context(n, _flags(n, neighbours), _flags(n, previous), _flags(n, hot),
                   _flags(n, cold), missing, never, pairs)

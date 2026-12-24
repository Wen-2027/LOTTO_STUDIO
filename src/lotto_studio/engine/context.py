"""History-derived quantities needed by the conditions (SPEC 1.2)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..domain.models import Request

S07_MIN_PERIODS = 50


@dataclass
class Context:
    """Number categories are boolean arrays indexed by number (index 0 unused)."""
    n: int
    neighbours: np.ndarray
    previous: np.ndarray
    hot: np.ndarray
    cold: np.ndarray
    missing: np.ndarray                  # gap >= theta
    never_seen: tuple[int, ...]
    pair_counts: np.ndarray | None       # co-occurrence matrix, last W periods


def data_gaps(request: Request) -> list[str]:
    """Reasons why enabled conditions cannot be evaluated; empty when data suffice."""
    conds, have = request.conditions, len(request.history)
    gaps: list[str] = []
    for cid in ("S01", "S14"):
        if conds[cid].enabled and request.previous_main is None:
            gaps.append(f"{cid}: previous draw missing (enter previous_draw or disable {cid})")
    needs: dict[str, int] = {}
    for cid in ("S06", "S13"):
        if conds[cid].enabled:
            needs[cid] = int(conds[cid].params["W"])
    if conds["S07"].enabled:
        needs["S07"] = max(S07_MIN_PERIODS, int(conds["S07"].params["theta"]))
    gaps += [f"{cid}: needs {need} periods of history, got {have}"
             for cid, need in needs.items() if have < need]
    return gaps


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


def build_context(request: Request) -> Context:
    """Call only after data_gaps() returned empty."""
    n, conds, total = request.game.n, request.conditions, len(request.history)
    previous = request.previous_main or ()
    r = int(conds["S01"].params["r"])
    neighbours = [x for x in range(1, n + 1) if any(1 <= abs(x - d) <= r for d in previous)]

    incidence = _incidence(request)
    seen = incidence.any(axis=0)
    if total:
        gap = np.where(seen, incidence[::-1].argmax(axis=0), total)
    else:
        gap = np.zeros(n + 1, dtype=np.intp)

    hot: list[int] = []
    cold: list[int] = []
    if conds["S06"].enabled:
        window, h = int(conds["S06"].params["W"]), int(conds["S06"].params["h"])
        freq = incidence[-window:].sum(axis=0)
        numbers = np.arange(1, n + 1)
        # lexsort: last key is primary -> count desc, then recency, then number asc
        order = numbers[np.lexsort((numbers, gap[1:], -freq[1:]))]
        hot, cold = order[:h].tolist(), order[-h:].tolist()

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

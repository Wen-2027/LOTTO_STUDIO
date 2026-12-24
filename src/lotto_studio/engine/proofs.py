"""The five infeasibility proofs of SPEC 5.2 that need no search (2, 3, 4)."""
from __future__ import annotations

from typing import Mapping

import numpy as np

from ..domain.conditions import Condition
from ..domain.games import PICK
from ..domain.models import Request
from .context import Context

SECOND_POOL_LIMIT = 8


def proof_capacity(request: Request) -> str | None:
    """Proof 2: more tickets than the hard constraints can ever hold."""
    game, m = request.game, request.m
    if request.h4_disjoint and m > game.n // PICK:
        return f"H4 allows at most {game.n // PICK} disjoint tickets, requested {m}"
    if game.second_n and request.h6_second_disjoint and m > SECOND_POOL_LIMIT:
        return f"H6 allows at most {SECOND_POOL_LIMIT} tickets, requested {m}"
    return None


def proof_counting(request: Request, conditions: Mapping[str, Condition],
                   ctx: Context) -> str | None:
    """Proof 3: every ticket needs >= lo numbers of a category that is too small."""
    if not request.h4_disjoint:
        return None
    n = ctx.n
    numbers = np.arange(1, n + 1)
    needs: list[tuple[str, int, int]] = []  # (label, per-ticket lower bound, category size)

    def split(cid: str, label: str, inside: int, bounds: object) -> None:
        lo, hi = bounds  # type: ignore[misc]
        needs.append((f"{cid} {label}", lo, inside))
        needs.append((f"{cid} non-{label}", PICK - hi, n - inside))

    if (c := conditions["S02"]).enabled:
        split("S02", "odd", int((numbers % 2 == 1).sum()), c.params["range"])
    if (c := conditions["S05"]).enabled:
        split("S05", "big", int((numbers > c.params["tau"]).sum()), c.params["range"])
    if (c := conditions["S06"]).enabled:
        split("S06", "hot", int(ctx.hot.sum()), c.params["hot_range"])
        split("S06", "cold", int(ctx.cold.sum()), c.params["cold_range"])
    if (c := conditions["S07"]).enabled:
        split("S07", "missing", int(ctx.missing.sum()), c.params["range"])
    if (c := conditions["S14"]).enabled:
        split("S14", "repeat", int(ctx.previous.sum()), c.params["range"])
    for label, lo, size in needs:
        if request.m * lo > size:
            return f"{label}: {request.m} tickets need {request.m * lo} numbers, only {size} exist"
    return None


def proof_sum(request: Request, conditions: Mapping[str, Condition]) -> str | None:
    """Proof 4: the 6m smallest / largest numbers cannot satisfy the sum window."""
    c = conditions["S03"]
    used = PICK * request.m
    if not (request.h4_disjoint and c.enabled) or used > request.game.n:
        return None
    lo, hi = c.params["range"]  # type: ignore[misc]
    smallest = used * (used + 1) // 2
    largest = used * (2 * request.game.n - used + 1) // 2
    if smallest > request.m * hi:
        return f"S03: smallest total {smallest} exceeds m*hi={request.m * hi}"
    if largest < request.m * lo:
        return f"S03: largest total {largest} is below m*lo={request.m * lo}"
    return None

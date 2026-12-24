"""Infeasibility arguments that need no search (SPEC 5.2 proofs 2, 3, 4)."""
from __future__ import annotations

from typing import Mapping

import numpy as np

from ..domain.conditions import Condition
from ..domain.games import PICK
from ..domain.models import Request
from .context import Context

SECOND_POOL_LIMIT = 8


def capacity(request: Request) -> tuple[int, str] | None:
    """Proof 2: (most tickets the hard constraints can hold, reason) if m exceeds it."""
    game, m = request.game, request.m
    cap, reason = m, ""
    if request.h4_disjoint and cap > game.n // PICK:
        cap = game.n // PICK
        reason = f"H4 allows at most {cap} disjoint tickets, requested {m}"
    if game.second_n and request.h6_second_disjoint and cap > SECOND_POOL_LIMIT:
        cap = SECOND_POOL_LIMIT
        reason = f"H6 allows at most {cap} tickets, requested {m}"
    return (cap, reason) if reason else None


def proof_counting(request: Request, conditions: Mapping[str, Condition],
                   ctx: Context, m: int) -> str | None:
    """Proof 3: every ticket needs >= lo numbers of a category that is too small."""
    if not request.h4_disjoint:
        return None
    n = ctx.n
    numbers = np.arange(1, n + 1)
    needs: list[tuple[str, int, int]] = []  # (label, per-ticket lower bound, category size)

    def split(cid: str, label: str, inside: int, lo: int, hi: int) -> None:
        needs.append((f"{cid} {label}", lo, inside))
        needs.append((f"{cid} non-{label}", PICK - hi, n - inside))

    def bounded(cid: str, label: str, inside: int, bounds: object) -> None:
        split(cid, label, inside, *bounds)  # type: ignore[misc]

    if (c := conditions["S02"]).enabled:
        bounded("S02", "odd", int((numbers % 2 == 1).sum()), c.params["range"])
    if (c := conditions["S05"]).enabled:
        allowed: tuple[int, ...] = c.params["big"]  # type: ignore[assignment]
        split("S05", "big", int((numbers > c.params["tau"]).sum()), min(allowed), max(allowed))
    if (c := conditions["S06"]).enabled:
        bounded("S06", "hot", int(ctx.hot.sum()), c.params["hot_range"])
        bounded("S06", "cold", int(ctx.cold.sum()), c.params["cold_range"])
    if (c := conditions["S07"]).enabled:
        bounded("S07", "missing", int(ctx.missing.sum()), c.params["range"])
    if (c := conditions["S14"]).enabled:
        bounded("S14", "repeat", int(ctx.previous.sum()), c.params["range"])
    for label, lo, size in needs:
        if m * lo > size:
            return f"{label}: {m} tickets need {m * lo} numbers, only {size} exist"
    return None


def proof_sum(request: Request, conditions: Mapping[str, Condition], m: int) -> str | None:
    """Proof 4: the 6m smallest / largest numbers cannot satisfy the sum window."""
    c = conditions["S03"]
    used = PICK * m
    if not (request.h4_disjoint and c.enabled) or used > request.game.n:
        return None
    lo, hi = c.params["range"]  # type: ignore[misc]
    smallest = used * (used + 1) // 2
    largest = used * (2 * request.game.n - used + 1) // 2
    if smallest > m * hi:
        return f"S03: smallest total {smallest} exceeds m*hi={m * hi}"
    if largest < m * lo:
        return f"S03: largest total {largest} is below m*lo={m * lo}"
    return None

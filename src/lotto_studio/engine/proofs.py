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
    pool = game.n - len(request.exclude)
    if request.h4_disjoint and cap > pool // PICK:
        cap = pool // PICK
        reason = f"H4 allows at most {cap} disjoint tickets, requested {m}"
    elif pool < PICK:
        cap = 0
        reason = f"only {pool} numbers are not excluded, a ticket needs {PICK}"
    seconds = SECOND_POOL_LIMIT - len(request.exclude_second)
    if game.second_n and request.h6_second_disjoint and cap > seconds:
        cap = seconds
        reason = f"H6 allows at most {cap} tickets, requested {m}"
    elif game.second_n and not seconds:
        cap = 0
        reason = "every second-zone number is excluded"
    if request.include_scope == "each" and cap > 1:
        if request.include and request.h4_disjoint:
            cap, reason = 1, "H4 forbids the same included number in two tickets"
        elif request.include_second and request.h6_second_disjoint:
            cap, reason = 1, "H6 forbids the same second-zone number in two tickets"
    return (cap, reason) if reason else None


def proof_included(request: Request, m: int) -> str | None:
    """Proof 2: m tickets cannot hold the included numbers."""
    main, second = len(request.include), len(request.include_second)
    if request.include_scope == "each":
        if main > PICK:
            return f"{main} included numbers, one ticket holds {PICK}"
        if second > 1:
            return f"{second} included second-zone numbers, one ticket holds 1"
        return None
    if main > PICK * m:
        return f"{main} included numbers, {m} tickets hold {PICK * m}"
    if second > m:
        return f"{second} included second-zone numbers for {m} tickets"
    return None


def proof_counting(request: Request, conditions: Mapping[str, Condition],
                   ctx: Context, m: int) -> str | None:
    """Proof 3: every ticket needs >= lo numbers of a category that is too small."""
    if not request.h4_disjoint:
        return None
    numbers = np.setdiff1d(np.arange(1, ctx.n + 1), request.exclude)
    n = len(numbers)
    chosen = np.isin(numbers, request.include)     # all of them are among the 6m numbers
    # (label, per-ticket lower bound, category size, included numbers outside the category)
    needs: list[tuple[str, int, int, int]] = []

    def split(cid: str, label: str, members: np.ndarray, lo: int, hi: int) -> None:
        inside, held = int(members.sum()), int((members & chosen).sum())
        needs.append((f"{cid} {label}", lo, inside, len(request.include) - held))
        needs.append((f"{cid} non-{label}", PICK - hi, n - inside, held))

    def bounded(cid: str, label: str, members: np.ndarray, bounds: object) -> None:
        split(cid, label, members, *bounds)  # type: ignore[misc]

    if (c := conditions["S02"]).enabled:
        bounded("S02", "odd", numbers % 2 == 1, c.params["range"])
    if (c := conditions["S05"]).enabled:
        allowed: tuple[int, ...] = c.params["big"]  # type: ignore[assignment]
        split("S05", "big", numbers > c.params["tau"], min(allowed), max(allowed))
    if (c := conditions["S06"]).enabled:
        bounded("S06", "hot", ctx.hot[numbers], c.params["hot_range"])
        bounded("S06", "cold", ctx.cold[numbers], c.params["cold_range"])
    if (c := conditions["S07"]).enabled:
        bounded("S07", "missing", ctx.missing[numbers], c.params["range"])
    if (c := conditions["S14"]).enabled:
        bounded("S14", "repeat", ctx.previous[numbers], c.params["range"])
    for label, lo, size, others in needs:
        if m * lo > size:
            return f"{label}: {m} tickets need {m * lo} numbers, only {size} exist"
        if m * lo > PICK * m - others:
            return (f"{label}: {m} tickets need {m * lo} numbers, "
                    f"included numbers leave room for {max(0, PICK * m - others)}")
    return None


def proof_sum(request: Request, conditions: Mapping[str, Condition], m: int) -> str | None:
    """Proof 4: the 6m smallest / largest numbers cannot satisfy the sum window."""
    c = conditions["S03"]
    used = PICK * m
    taken = sum(request.include)                   # part of every possible set of 6m
    rest = [x for x in range(1, request.game.n + 1)
            if x not in request.exclude and x not in request.include]
    free = used - len(request.include)
    if not (request.h4_disjoint and c.enabled) or not 0 <= free <= len(rest):
        return None
    lo, hi = c.params["range"]  # type: ignore[misc]
    smallest = taken + sum(rest[:free])
    largest = taken + sum(rest[len(rest) - free:])
    if smallest > m * hi:
        return f"S03: smallest total {smallest} exceeds m*hi={m * hi}"
    if largest < m * lo:
        return f"S03: largest total {largest} is below m*lo={m * lo}"
    return None

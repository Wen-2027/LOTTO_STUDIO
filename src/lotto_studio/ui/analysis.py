"""What the produced tickets actually measure on every condition. No Streamlit.

The verdict of a condition is the engine's own predicate. The measured value comes from
the engine's history context and helpers; what the engine never returns as a number (the
odd count, the sum, ...) is counted here and test_ui_analysis holds it to that predicate.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from itertools import combinations
from typing import Any, Mapping, Sequence

import numpy as np

from ..domain.conditions import Condition
from ..domain.games import PICK
from ..domain.models import Response, Ticket, parse_request
from ..engine.context import Context, build_context
from ..engine.filters import ac_value, build_predicate, mask_of, short_runs
from .texts import ratio_name

APPLIED, RELAXED, WEIGHT, OFF, RELAXED_OFF, SUSPENDED = (
    "applied", "relaxed", "weight", "off", "relaxed_off", "suspended")


@dataclass(frozen=True)
class Check:
    """One condition over all tickets, in ticket order."""
    condition: str
    state: str
    requested: Condition
    final: Condition
    actual: tuple[str, ...] | None    # None: switched off by the user or no data
    passed: tuple[bool, ...] | None   # None: the condition restricted nothing


@dataclass(frozen=True)
class Coverage:
    counts: Mapping[int, int]               # number -> tickets holding it (0 included)
    owners: Mapping[int, tuple[int, ...]]   # number -> ticket positions, from 1
    pairs: tuple[tuple[int, int, int], ...]  # (shared numbers, ticket, ticket), most first
    second: tuple[int, ...]                 # distinct second-zone numbers

    @property
    def covered(self) -> int:
        return sum(c > 0 for c in self.counts.values())

    @property
    def repeated(self) -> int:
        return sum(c > 1 for c in self.counts.values())


@dataclass(frozen=True)
class Analysis:
    checks: tuple[Check, ...]
    coverage: Coverage


def measure(cid: str, params: Mapping[str, Any], main: tuple[int, ...],
            ctx: Context) -> tuple[int, ...]:
    """The quantities SPEC 1.2 restricts for this condition."""
    numbers = np.array(main, dtype=np.int16)
    deltas = [b - a for a, b in zip(main, main[1:])]
    if cid == "S01":
        return int(ctx.neighbours[numbers].sum()), int(ctx.previous[numbers].sum())
    if cid == "S02":
        return (sum(x % 2 for x in main),)
    if cid == "S03":
        return (sum(main),)
    if cid == "S04":
        mask = np.array([mask_of(numbers)])
        return (next(c for c in range(1, PICK + 1) if short_runs(mask, c)[0]),)
    if cid == "S05":
        return (sum(x > params["tau"] for x in main),)
    if cid == "S06":
        return int(ctx.hot[numbers].sum()), int(ctx.cold[numbers].sum())
    if cid == "S07":
        return (int(ctx.missing[numbers].sum()),)
    if cid == "S08":
        return (int(ac_value(numbers[None, :])[0]),)
    if cid == "S09":
        return (max(Counter(x % 10 for x in main).values()),)
    if cid == "S10":
        sections = Counter(min((x - 1) // 10, 4) for x in main)
        return max(sections.values()), len(sections)
    if cid == "S11":
        return (main[-1] - main[0],)
    if cid == "S12":
        return min(deltas), max(deltas)
    if cid == "S13":
        assert ctx.pair_counts is not None
        return (max(int(ctx.pair_counts[i, j]) for i, j in combinations(main, 2)),)
    if cid == "S14":
        return (int(ctx.previous[numbers].sum()),)
    raise ValueError(f"no measure for {cid}")


def describe(cid: str, value: tuple[int, ...]) -> str:
    if cid == "S01":
        return f"鄰{value[0]}原{value[1]}"
    if cid == "S05":
        return ratio_name(value[0])
    if cid == "S06":
        return f"熱{value[0]}冷{value[1]}"
    if cid == "S10":
        return f"{value[0]}個{value[1]}段"
    if cid == "S12":
        return f"{value[0]}～{value[1]}"
    return str(value[0])


def coverage(tickets: Sequence[Ticket], n: int) -> Coverage:
    owners: dict[int, tuple[int, ...]] = {x: () for x in range(1, n + 1)}
    for index, ticket in enumerate(tickets, 1):
        for x in ticket.main:
            owners[x] += (index,)
    pairs = [(len(set(a.main) & set(b.main)), i, j)
             for (i, a), (j, b) in combinations(enumerate(tickets, 1), 2)]
    pairs.sort(key=lambda p: (-p[0], p[1], p[2]))
    return Coverage({x: len(o) for x, o in owners.items()}, owners, tuple(pairs),
                    tuple(sorted({t.second for t in tickets if t.second is not None})))


def analyse(payload: Mapping[str, Any], response: Response) -> Analysis | None:
    """None when the response holds no tickets."""
    if not response.tickets:
        return None
    request = parse_request(payload)
    suspended = {s.condition for s in response.suspended}
    # the context skips what is switched off; a condition relaxed until it was switched
    # off is still measured, with the parameters it had last
    final = {cid: replace(c, enabled=request.conditions[cid].enabled and cid not in suspended)
             for cid, c in response.applied_conditions.items()}
    ctx = build_context(request, final)
    mains = [t.main for t in response.tickets]
    chunk = np.array(mains, dtype=np.int16)
    masks = np.array([mask_of(row) for row in chunk], dtype=np.uint64)
    checks = []
    for cid, applied in response.applied_conditions.items():
        original = request.conditions[cid]
        if cid in suspended:
            state = SUSPENDED
        elif not original.enabled:
            state = OFF
        elif not applied.enabled:
            state = RELAXED_OFF
        elif cid == "S01":
            state = WEIGHT
        else:
            state = APPLIED if applied == original else RELAXED
        actual = passed = None
        if state not in (SUSPENDED, OFF):
            actual = tuple(describe(cid, measure(cid, applied.params, m, ctx)) for m in mains)
        if state in (APPLIED, RELAXED):
            passed = tuple(bool(x) for x in build_predicate(cid, applied, ctx)(chunk, masks))
        checks.append(Check(cid, state, original, applied, actual, passed))
    return Analysis(tuple(checks), coverage(response.tickets, request.game.n))

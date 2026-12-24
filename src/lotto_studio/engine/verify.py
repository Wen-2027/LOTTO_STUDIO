"""Independent re-check of produced tickets.

Deliberately plain Python that shares no predicate or statistics code with the
solver, so a defect on one side is caught by the other.
"""
from __future__ import annotations

from collections import Counter
from itertools import combinations
from typing import Mapping, Sequence

from ..domain.conditions import Condition
from ..domain.models import Request, Ticket


def _run_length(a: Sequence[int]) -> int:
    present = set(a)
    best = 0
    for x in a:
        length = 1
        while x + length in present:
            length += 1
        best = max(best, length)
    return best


def _gap(request: Request, x: int) -> int:
    for age, draw in enumerate(reversed(request.history)):
        if x in draw.main:
            return age
    return len(request.history)


def _passes(cid: str, p: Mapping, a: tuple[int, ...], request: Request) -> bool:
    def inside(value: int, key: str = "range") -> bool:
        return p[key][0] <= value <= p[key][1]

    previous = set(request.previous_main or ())
    deltas = [y - x for x, y in zip(a, a[1:])]
    if cid == "S01":
        return True
    if cid == "S02":
        return inside(len([x for x in a if x % 2]))
    if cid == "S03":
        return inside(sum(a))
    if cid == "S04":
        return _run_length(a) <= p["c"]
    if cid == "S05":
        return inside(len([x for x in a if x > p["tau"]]))
    if cid == "S06":
        freq = Counter(x for d in request.history[-p["W"]:] for x in d.main)
        ranked = sorted(range(1, request.game.n + 1),
                        key=lambda x: (-freq[x], _gap(request, x), x))
        return (inside(len(set(a) & set(ranked[:p["h"]])), "hot_range")
                and inside(len(set(a) & set(ranked[-p["h"]:])), "cold_range"))
    if cid == "S07":
        return inside(sum(_gap(request, x) >= p["theta"] for x in a))
    if cid == "S08":
        return inside(len({y - x for x, y in combinations(a, 2)}) - 5)
    if cid == "S09":
        return max(Counter(x % 10 for x in a).values()) <= p["M"]
    if cid == "S10":
        sections = Counter(min((x - 1) // 10, 4) for x in a)
        return max(sections.values()) <= p["u"] and len(sections) >= p["v"]
    if cid == "S11":
        return inside(max(a) - min(a))
    if cid == "S12":
        return min(deltas) >= p["p"] and max(deltas) <= p["q"]
    if cid == "S13":
        recent = [set(d.main) for d in request.history[-p["W"]:]]
        return all(sum(i in d and j in d for d in recent) <= p["cmax"]
                   for i, j in combinations(a, 2))
    if cid == "S14":
        return inside(len(set(a) & previous))
    return False  # unknown condition: fail closed


def verify_tickets(request: Request, tickets: Sequence[Ticket],
                   applied: Mapping[str, Condition]) -> list[str]:
    """Return every violation of H1-H7 and the enabled conditions (empty = valid)."""
    game, errors = request.game, []
    if len(tickets) != request.m:
        errors.append(f"expected {request.m} tickets, got {len(tickets)}")
    for cid, original in request.conditions.items():
        final = applied.get(cid)
        if final is None:
            errors.append(f"{cid}: missing from applied conditions")
        elif (original.locked or request.mode == "strict" or cid == "S01") and final != original:
            errors.append(f"{cid}: changed although not relaxable")
        elif final.enabled and not original.enabled:
            errors.append(f"{cid}: enabled by the engine")
    for index, ticket in enumerate(tickets):
        a = ticket.main
        if len(a) != 6 or len(set(a)) != 6 or tuple(sorted(a)) != tuple(a) \
                or not all(1 <= x <= game.n for x in a):
            errors.append(f"ticket {index}: H1-H3 violated")
            continue
        second_ok = (ticket.second is None if not game.second_n
                     else ticket.second is not None and 1 <= ticket.second <= game.second_n)
        if not second_ok:
            errors.append(f"ticket {index}: H5 violated")
        errors += [f"ticket {index}: {cid} violated" for cid, c in applied.items()
                   if c.enabled and not _passes(cid, c.params, a, request)]
    for (i, x), (j, y) in combinations(enumerate(tickets), 2):
        if request.h4_disjoint and set(x.main) & set(y.main):
            errors.append(f"tickets {i},{j}: H4 violated")
        if x.main == y.main:
            errors.append(f"tickets {i},{j}: identical")
    if game.second_n and request.h6_second_disjoint:
        if len({t.second for t in tickets}) != len(tickets):
            errors.append("H6 violated")
    return errors

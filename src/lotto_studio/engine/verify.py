"""Independent re-check of produced tickets.

Deliberately plain Python that shares no predicate, statistics or data-shortage
code with the solver, so a defect on one side is caught by the other.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import replace
from itertools import combinations
from typing import Mapping, Sequence

from ..domain.conditions import Condition
from ..domain.models import Request, Suspension, Ticket


def _previous(request: Request) -> tuple[int, ...] | None:
    if request.previous_draw is not None:
        return request.previous_draw
    if request.previous_from == "none" or not request.history:
        return None
    return request.history[-1].main


def _lacks_data(cid: str, p: Mapping, request: Request) -> bool:
    """Whether the data supplied cannot support this condition."""
    have = len(request.history)
    if cid in ("S01", "S14"):
        return _previous(request) is None
    if cid == "S06":
        return have < (p["W"] if p["W"] else 20)
    if cid == "S07":
        return have < 50 or have < p["theta"]
    if cid == "S13":
        return have < p["W"]
    return False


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

    previous = set(_previous(request) or ())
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
        return len([x for x in a if x > p["tau"]]) in p["big"]
    if cid == "S06":
        window = request.history[-p["W"]:] if p["W"] else request.history
        freq = Counter(x for d in window for x in d.main)
        ranked = sorted(range(1, request.game.n + 1),
                        key=lambda x: (-freq[x], _gap(request, x), x))
        return (inside(len(set(a) & set(ranked[:p["hot_n"]])), "hot_range")
                and inside(len(set(a) & set(ranked[-p["cold_n"]:])), "cold_range"))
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


def _conditions(request: Request, applied: Mapping[str, Condition],
                suspended: Sequence[Suspension]) -> list[str]:
    """Check that only permitted changes were made to the requested conditions."""
    errors: list[str] = []
    free = request.game.n - len(request.exclude)
    each = request.include_scope == "each" and request.m > 1
    over_capacity = bool(
        (request.h4_disjoint and request.m > free // 6)
        or (request.game.second_n and request.h6_second_disjoint
            and request.m > request.game.second_n - len(request.exclude_second))
        or (each and request.include and request.h4_disjoint)
        or (each and request.include_second and request.h6_second_disjoint))
    fixed_all = request.mode == "strict" or over_capacity
    paused = [s.condition for s in suspended]
    if len(set(paused)) != len(paused) or set(paused) - set(request.conditions):
        errors.append("suspended list is malformed")
    for cid, original in request.conditions.items():
        final = applied.get(cid)
        if final is None:
            errors.append(f"{cid}: missing from applied conditions")
            continue
        lacking = original.enabled and _lacks_data(cid, original.params, request)
        if cid in paused:
            if not lacking or original.locked:
                errors.append(f"{cid}: suspended without reason or although locked")
            if final != replace(original, enabled=False):
                errors.append(f"{cid}: suspended condition is not simply switched off")
            continue
        if lacking:
            errors.append(f"{cid}: used although data are missing")
        if (original.locked or fixed_all or cid == "S01") and final != original:
            errors.append(f"{cid}: changed although not relaxable")
        elif final.enabled and not original.enabled:
            errors.append(f"{cid}: enabled by the engine")
        elif final.locked != original.locked:
            errors.append(f"{cid}: lock changed")
    return errors


def _chosen(request: Request, tickets: Sequence[Ticket]) -> list[str]:
    """Included and excluded numbers (SPEC 11); they bind a PARTIAL result too."""
    errors = [f"ticket {i}: excluded number used" for i, t in enumerate(tickets)
              if set(t.main) & set(request.exclude) or t.second in request.exclude_second]
    include, second = set(request.include), set(request.include_second)
    if request.include_scope == "each":
        errors += [f"ticket {i}: included number missing" for i, t in enumerate(tickets)
                   if not include <= set(t.main) or (second and {t.second} != second)]
    elif tickets:
        if not include <= {x for t in tickets for x in t.main}:
            errors.append("an included number is in no ticket")
        if not second <= {t.second for t in tickets}:
            errors.append("an included second-zone number is in no ticket")
    return errors


def verify_tickets(request: Request, tickets: Sequence[Ticket],
                   applied: Mapping[str, Condition], *,
                   suspended: Sequence[Suspension] = (), partial: bool = False) -> list[str]:
    """Return every violation of H1-H7 and the applied conditions (empty = valid).

    partial=True checks a PARTIAL result: at least 1 and fewer than m tickets.
    """
    game = request.game
    errors: list[str] = []
    if partial and not 1 <= len(tickets) < request.m:
        errors.append(f"partial result must hold 1 to {request.m - 1} tickets, got {len(tickets)}")
    elif not partial and len(tickets) != request.m:
        errors.append(f"expected {request.m} tickets, got {len(tickets)}")
    errors += _conditions(request, applied, suspended)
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
        # a condition without data cannot be evaluated; _conditions already reported it
        errors += [f"ticket {index}: {cid} violated" for cid, c in applied.items()
                   if c.enabled and not _lacks_data(cid, c.params, request)
                   and not _passes(cid, c.params, a, request)]
    for (i, x), (j, y) in combinations(enumerate(tickets), 2):
        if request.h4_disjoint and set(x.main) & set(y.main):
            errors.append(f"tickets {i},{j}: H4 violated")
        if set(x.main) == set(y.main):
            errors.append(f"tickets {i},{j}: identical")
    if game.second_n and request.h6_second_disjoint:
        if len({t.second for t in tickets}) != len(tickets):
            errors.append("H6 violated")
    errors += _chosen(request, tickets)
    return errors

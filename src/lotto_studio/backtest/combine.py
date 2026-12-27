"""Several exclusion rules at once, and several tickets at once (T-83; ARCHITECTURE 6.8).

Nothing here switches a rule on or changes a selection; the caller says which rules apply.

Combining. Zero overlap between m tickets needs U >= 6m usable numbers, U = n minus the
union of everything excluded. When the union leaves fewer, automatic rules are dropped in
a fixed order, latest registered first (X10 before ... before X01), until 6m fit; then,
earliest first, every dropped rule that still fits is put back, so no rule is dropped
that did not have to be. Locked rules and hand-typed exclusions are never dropped: if
they alone leave fewer than 6m, the answer is "not feasible" and says so.

Tickets. P(some ticket has at least r of the six) = #{D : max_j |D n T_j| >= r} / C(n,6),
counted over every combination D. It compares plans of more than one ticket; the chance
of one ticket is the same whatever numbers it holds.

Cost: O(R^2 * n) to combine R rules; O(C(n,6) * m) to count.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import comb
from typing import Collection, Sequence

import numpy as np

from ..domain.games import GAMES, PICK
from ..engine.combos import iter_blocks
from ..engine.filters import mask_of
from .exclusion import Rule, registered


@dataclass(frozen=True)
class Combined:
    excluded: frozenset[int]      # hand-typed and every applied rule
    applied: tuple[Rule, ...]     # in registration order
    relaxed: tuple[Rule, ...]     # dropped to leave room, in registration order
    feasible: bool                # False: locked and hand-typed alone leave too few


def _numbers(game: str, values: Collection[int], what: str) -> frozenset[int]:
    n = GAMES[game].n
    out = frozenset(values)
    if any(type(x) is not int or not 1 <= x <= n for x in out):
        raise ValueError(f"{what} must be whole numbers from 1 to {n}")
    return out


def combine(game: str, m: int, automatic: Sequence[tuple[Rule, Collection[int]]],
            hand: Collection[int] = (), locked: Collection[Rule] = (),
            disjoint: bool = True) -> Combined:
    """`automatic`: each applying rule with the numbers it would leave out of this draw."""
    if type(m) is not int or m < 1:
        raise ValueError("m must be a positive whole number")
    order = {rule: index for index, rule in enumerate(registered(game))}
    sets: dict[Rule, frozenset[int]] = {}
    for rule, values in automatic:
        if rule not in order or rule in sets:
            raise ValueError("rules must be registered for this game and named once")
        sets[rule] = _numbers(game, values, rule.code)
    if set(locked) - set(sets):
        raise ValueError("a locked rule must be among the automatic ones")
    n, need = GAMES[game].n, PICK * (m if disjoint else 1)
    base = _numbers(game, hand, "hand")

    def union(rules: Collection[Rule]) -> frozenset[int]:
        return base.union(*(sets[r] for r in rules))

    by_order = sorted(sets, key=order.__getitem__)
    kept = set(by_order)
    for rule in reversed(by_order):
        if n - len(union(kept)) >= need:
            break
        if rule not in locked:
            kept.discard(rule)
    feasible = n - len(union(kept)) >= need
    if feasible:
        for rule in by_order:
            if rule not in kept and n - len(union(kept | {rule})) >= need:
                kept.add(rule)
    return Combined(union(kept), tuple(r for r in by_order if r in kept),
                    tuple(r for r in by_order if r not in kept), feasible)


def union_share(game: str, tickets: Sequence[Collection[int]], at_least: int) -> float:
    """Share of all draws in which some ticket holds at least `at_least` drawn numbers."""
    if type(at_least) is not int or not 0 <= at_least <= PICK:
        raise ValueError(f"at_least must be 0 to {PICK}")
    masks = []
    for ticket in tickets:
        numbers = _numbers(game, ticket, "ticket")
        if len(numbers) != PICK or len(ticket) != PICK:
            raise ValueError(f"a ticket has {PICK} different numbers")
        masks.append(mask_of(np.array(sorted(numbers))))
    n, hits = GAMES[game].n, 0
    for _, draws in iter_blocks(n):
        found = np.zeros(len(draws), dtype=bool)
        for mask in masks:
            found |= np.bitwise_count(draws & mask) >= at_least
        hits += int(np.count_nonzero(found))
    return hits / comb(n, PICK)

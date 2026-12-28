"""Several exclusion rules at once, and several tickets at once (T-83; ARCHITECTURE 6.8).

Nothing here switches a rule on or changes a selection; the caller says which rules apply.

Combining. U = n minus the union of everything excluded. m tickets with zero overlap need
U >= 6m; with overlap allowed they must still differ, so C(U,6) >= m. When the union
leaves too few, automatic rules are dropped in a fixed order, latest registered first
(X10 before ... before X01), until there is room; then, earliest first, every dropped
rule that still fits is put back, so a feasible answer drops no rule it did not have to.
Locked rules and hand-typed exclusions are never dropped: if they alone leave too few,
the answer is "not feasible", with every unlocked rule listed as dropped.

Required numbers are the person's hard condition (SPEC 11): an automatic rule, locked or
not, never leaves one out. "Feasible" means the exclusions leave room; the engine's own
proofs still decide whether the tickets exist.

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
from ..domain.models import Draw
from .exclusion import Rule, next_excluded, registered


@dataclass(frozen=True)
class Combined:
    excluded: frozenset[int]      # hand-typed and every applied rule
    applied: tuple[Rule, ...]     # in registration order
    relaxed: tuple[Rule, ...]     # dropped to leave room, in registration order
    feasible: bool                # False: locked and hand-typed alone leave too few
    spared: frozenset[int]        # required numbers some applied rule would have left out


def _numbers(game: str, values: Collection[int], what: str) -> frozenset[int]:
    n = GAMES[game].n
    out = frozenset(values)
    if any(type(x) is not int or not 1 <= x <= n for x in out):
        raise ValueError(f"{what} must be whole numbers from 1 to {n}")
    return out


def combine(game: str, m: int, automatic: Sequence[tuple[Rule, Collection[int]]],
            hand: Collection[int] = (), locked: Collection[Rule] = (),
            disjoint: bool = True, include: Collection[int] = ()) -> Combined:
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
    n = GAMES[game].n
    need = PICK * m if disjoint else next(
        (u for u in range(PICK, n + 1) if comb(u, PICK) >= m), n + 1)
    base, wanted = _numbers(game, hand, "hand"), _numbers(game, include, "include")
    if base & wanted:
        raise ValueError("a number cannot be both required and left out by hand")

    def union(rules: Collection[Rule]) -> frozenset[int]:
        return base.union(*(sets[r] - wanted for r in rules))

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
                    tuple(r for r in by_order if r not in kept), feasible,
                    wanted.intersection(frozenset().union(*(sets[r] for r in kept))))


def next_draw(game: str, m: int, rules: Sequence[Rule], segment: Sequence[Draw],
              hand: Collection[int] = (), disjoint: bool = True,
              include: Collection[int] = ()) -> tuple[dict[Rule, frozenset[int]], Combined]:
    """Each rule's set for the draw after the last one of `segment` (gap-free), and them
    combined, none locked. Nothing but `segment` is read."""
    sets = {rule: next_excluded(game, rule, segment) for rule in rules}
    return sets, combine(game, m, list(sets.items()), hand=hand, disjoint=disjoint,
                         include=include)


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

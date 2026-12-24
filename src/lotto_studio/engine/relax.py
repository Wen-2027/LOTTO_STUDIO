"""Auto-relax sequence (SPEC 5.3). The order and step sizes are configurable."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterator, Mapping, Sequence

from ..domain.conditions import Condition, ParamValue, param_bounds
from ..domain.games import GameSpec


@dataclass(frozen=True)
class RelaxRule:
    condition: str
    steps: int
    # key -> delta for integers, (delta_lo, delta_hi) for ranges
    deltas: Mapping[str, int | tuple[int, int]]


DEFAULT_RELAX_SEQUENCE: tuple[RelaxRule, ...] = (
    RelaxRule("S13", 3, {"cmax": 2}),
    RelaxRule("S12", 3, {"p": -1, "q": 5}),
    RelaxRule("S11", 3, {"range": (-5, 5)}),
    RelaxRule("S10", 2, {"u": 1, "v": -1}),
    RelaxRule("S09", 2, {"M": 1}),
    RelaxRule("S08", 3, {"range": (-1, 1)}),
    RelaxRule("S07", 2, {"range": (-1, 1)}),
    RelaxRule("S06", 2, {"hot_range": (-1, 1), "cold_range": (-1, 1)}),
    RelaxRule("S14", 2, {"range": (0, 1)}),
    RelaxRule("S05", 2, {"range": (-1, 1)}),
    RelaxRule("S04", 2, {"c": 1}),
    RelaxRule("S02", 2, {"range": (-1, 1)}),
    RelaxRule("S03", 3, {"range": (-10, 10)}),
)


def _clamp(value: int, bounds: tuple[int, int]) -> int:
    return min(max(value, bounds[0]), bounds[1])


def _widen(game: GameSpec, cid: str, condition: Condition, rule: RelaxRule) -> Condition:
    bounds = param_bounds(game, cid)
    params: dict[str, ParamValue] = dict(condition.params)
    for key, delta in rule.deltas.items():
        if isinstance(delta, tuple):
            lo, hi = params[key]  # type: ignore[misc]
            params[key] = (_clamp(lo + delta[0], bounds[key]), _clamp(hi + delta[1], bounds[key]))
        else:
            upper = int(params["W"]) if key == "cmax" else bounds[key][1]
            params[key] = _clamp(int(params[key]) + delta, (bounds[key][0], upper))
    return replace(condition, params=params)


def relaxation_steps(
    game: GameSpec, original: Mapping[str, Condition], sequence: Sequence[RelaxRule],
) -> Iterator[tuple[str, Condition, Condition]]:
    """Yield cumulative effective steps (condition id, before, after).

    Only enabled, unlocked filters move; steps that clamp to no change are skipped.
    S01 never restricts the candidates and is never part of the sequence.
    """
    for rule in sequence:
        current = original[rule.condition]
        if not current.enabled or current.locked or rule.condition == "S01":
            continue
        for _ in range(rule.steps):
            widened = _widen(game, rule.condition, current, rule)
            if widened != current:
                yield rule.condition, current, widened
                current = widened
        yield rule.condition, current, replace(current, enabled=False)

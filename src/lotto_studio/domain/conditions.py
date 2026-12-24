"""Soft conditions S01-S14: parameter schema, defaults and validation (SPEC 1.2, 5.1)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Mapping

from .games import PICK, GameSpec

CONDITION_IDS: tuple[str, ...] = tuple(f"S{i:02d}" for i in range(1, 15))
DEFAULT_ENABLED: frozenset[str] = frozenset({"S01", "S02", "S03", "S04", "S05"})

ParamValue = int | float | tuple[int, int]


class RequestError(ValueError):
    """Any violation of the request contract (maps to INVALID_REQUEST)."""


@dataclass(frozen=True)
class Condition:
    enabled: bool
    locked: bool
    params: Mapping[str, ParamValue] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        params = {k: list(v) if isinstance(v, tuple) else v for k, v in self.params.items()}
        return {"enabled": self.enabled, "locked": self.locked, "params": params}


def as_int(value: Any, lo: int, hi: int, name: str) -> int:
    """Strict integer check: bool, float and str are rejected."""
    if type(value) is not int or not lo <= value <= hi:
        raise RequestError(f"{name} must be an integer in [{lo}, {hi}]")
    return value


def as_bool(value: Any, name: str) -> bool:
    if type(value) is not bool:
        raise RequestError(f"{name} must be a boolean")
    return value


def as_float(value: Any, lo: float, hi: float, name: str) -> float:
    # range first: math.isfinite overflows on huge ints; NaN fails the comparison
    if type(value) not in (int, float) or not lo <= value <= hi or not math.isfinite(value):
        raise RequestError(f"{name} must be a number in [{lo}, {hi}]")
    return float(value)


def as_range(value: Any, lo: int, hi: int, name: str) -> tuple[int, int]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise RequestError(f"{name} must be [lo, hi]")
    low = as_int(value[0], lo, hi, f"{name}.lo")
    high = as_int(value[1], lo, hi, f"{name}.hi")
    if low > high:
        raise RequestError(f"{name}: lo > hi")
    return low, high


def param_bounds(game: GameSpec, cid: str) -> dict[str, tuple[int, int]]:
    """Legal closed interval of every integer / range parameter."""
    n, (smin, smax) = game.n, game.sum_bounds
    table: dict[str, dict[str, tuple[int, int]]] = {
        "S01": {"r": (1, 5)},
        "S02": {"range": (0, PICK)},
        "S03": {"range": (smin, smax)},
        "S04": {"c": (1, PICK)},
        "S05": {"tau": (1, n - 1), "range": (0, PICK)},
        "S06": {"W": (10, 500), "h": (1, 15), "hot_range": (0, PICK), "cold_range": (0, PICK)},
        "S07": {"theta": (1, 200), "range": (0, PICK)},
        "S08": {"range": (0, 10)},
        "S09": {"M": (1, 5)},
        "S10": {"u": (1, PICK), "v": (1, 5)},
        "S11": {"range": (5, n - 1)},
        "S12": {"p": (1, 8), "q": (1, n - 5)},
        "S13": {"W": (50, 2000), "cmax": (0, 2000)},
        "S14": {"range": (0, PICK)},
    }
    return table[cid]


def default_params(game: GameSpec, cid: str) -> dict[str, ParamValue]:
    table: dict[str, dict[str, ParamValue]] = {
        "S01": {"r": 2, "beta": 0.5},
        "S02": {"range": (2, 4)},
        "S03": {"range": game.sum_default},
        "S04": {"c": 2},
        "S05": {"tau": 31, "range": (1, 6)},
        "S06": {"W": 50, "h": 10, "hot_range": (0, 3), "cold_range": (0, 2)},
        "S07": {"theta": 10, "range": (0, 3)},
        "S08": {"range": (6, 10)},
        "S09": {"M": 2},
        "S10": {"u": 3, "v": 3},
        "S11": {"range": (20, game.n - 1)},
        "S12": {"p": 1, "q": 25},
        "S13": {"W": 500, "cmax": game.cmax_default},
        "S14": {"range": (0, 2)},
    }
    return table[cid]


def default_conditions(game: GameSpec) -> dict[str, Condition]:
    return {c: Condition(c in DEFAULT_ENABLED, False, default_params(game, c)) for c in CONDITION_IDS}


def parse_condition(game: GameSpec, cid: str, raw: Any) -> Condition:
    """Merge a user entry over the default; omitted keys keep their default."""
    if not isinstance(raw, Mapping) or set(raw) - {"enabled", "locked", "params"}:
        raise RequestError(f"{cid}: expected keys enabled, locked, params")
    enabled = as_bool(raw.get("enabled", cid in DEFAULT_ENABLED), f"{cid}.enabled")
    locked = as_bool(raw.get("locked", False), f"{cid}.locked")
    given = raw.get("params", {})
    params = default_params(game, cid)
    if not isinstance(given, Mapping) or set(given) - set(params):
        raise RequestError(f"{cid}: unknown params key")
    bounds = param_bounds(game, cid)
    for key, value in given.items():
        name = f"{cid}.{key}"
        if key == "beta":
            params[key] = as_float(value, 0.0, 4.0, name)
        elif key.endswith("range"):
            params[key] = as_range(value, *bounds[key], name)
        else:
            params[key] = as_int(value, *bounds[key], name)
    if cid == "S13":
        if "cmax" in given:
            as_int(params["cmax"], 0, int(params["W"]), "S13.cmax")
        else:
            params["cmax"] = min(int(params["cmax"]), int(params["W"]))
    return Condition(enabled, locked, params)

"""Request / response contract (SPEC 5.1, D-025) and history_hash."""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from enum import Enum
from typing import Any, Mapping, Sequence

from .conditions import (CONDITION_IDS, DEFAULT_RELAX_ORDER, Condition, RequestError, as_bool,
                         as_int, default_conditions, parse_condition)
from .games import GAMES, PICK, GameSpec

__all__ = ["Status", "Draw", "Request", "Ticket", "RelaxationEntry", "Diagnostics",
           "Response", "PassCounts", "Suspension", "RequestError", "history_hash", "parse_request"]

DEFAULT_NODE_LIMIT = 2_000_000
DEFAULT_TIME_LIMIT_MS = 30_000
MAX_TICKETS_WITHOUT_H4 = 50
MAX_PERIOD_LENGTH = 32
_REQUEST_KEYS = frozenset({
    "game", "m", "mode", "conditions", "h4_disjoint", "h6_second_disjoint", "seed",
    "history", "previous_draw", "previous_from", "node_limit", "time_limit_ms", "relax_order",
    "include", "exclude", "include_second", "exclude_second", "include_scope",
})
INCLUDE_SCOPES = ("set", "each")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class Status(str, Enum):
    FEASIBLE = "FEASIBLE"
    INFEASIBLE = "INFEASIBLE"
    UNKNOWN = "UNKNOWN"
    PARTIAL = "PARTIAL"
    DATA_UNAVAILABLE = "DATA_UNAVAILABLE"
    INVALID_REQUEST = "INVALID_REQUEST"


@dataclass(frozen=True)
class Draw:
    period: str
    date: str
    main: tuple[int, ...]   # ascending
    extra: int | None


@dataclass(frozen=True)
class Request:
    game: GameSpec
    m: int
    mode: str
    conditions: Mapping[str, Condition]
    h4_disjoint: bool
    h6_second_disjoint: bool
    seed: int | None
    history: tuple[Draw, ...]
    previous_draw: tuple[int, ...] | None
    node_limit: int
    time_limit_ms: int                     # node_limit and time_limit_ms cover the whole request
    relax_order: tuple[str, ...] = DEFAULT_RELAX_ORDER
    # numbers the user requires or bans (SPEC 11): hard, never relaxed. include_scope
    # "set": each included number is in at least one ticket; "each": in every ticket.
    include: tuple[int, ...] = ()
    exclude: tuple[int, ...] = ()
    include_second: tuple[int, ...] = ()
    previous_from: str | None = None       # "daily", "none" or unstated
    exclude_second: tuple[int, ...] = ()
    include_scope: str = "set"

    @property
    def manual(self) -> bool:
        return bool(self.include or self.exclude or self.include_second or self.exclude_second)

    @property
    def previous_main(self) -> tuple[int, ...] | None:
        """Previous draw used by S01 / S14: what was supplied, else the end of the history
        unless the caller says that it is not the previous draw (previous_from "none")."""
        if self.previous_draw is not None:
            return self.previous_draw
        if self.previous_from == "none" or not self.history:
            return None
        return self.history[-1].main

    @property
    def previous_source(self) -> str | None:
        if self.previous_draw is not None:
            return self.previous_from or "user"
        return "history" if self.previous_main is not None else None


@dataclass(frozen=True)
class Ticket:
    main: tuple[int, ...]
    second: int | None


@dataclass(frozen=True)
class RelaxationEntry:
    condition: str
    before: Mapping[str, Any]
    after: Mapping[str, Any]
    reason: str


@dataclass(frozen=True)
class Suspension:
    """An unlocked condition switched off for this request because data are missing."""
    condition: str
    reason: str


@dataclass
class Diagnostics:
    feasible_count: int | None = None   # |F|; None when a proof made enumeration unnecessary
    pass_count_by_condition: dict[str, int] = field(default_factory=dict)
    proof: int | None = None            # SPEC 5.2 proof number 1-5
    limit_hit: str | None = None        # "node_limit" | "time_limit_ms"
    nodes: int = 0                      # cumulative over the whole request
    messages: list[str] = field(default_factory=list)


@dataclass
class Response:
    status: Status
    tickets: list[Ticket] = field(default_factory=list)
    applied_conditions: dict[str, Condition] = field(default_factory=dict)
    relaxation_log: list[RelaxationEntry] = field(default_factory=list)
    previous_source: str | None = None
    diagnostics: Diagnostics = field(default_factory=Diagnostics)
    seed: int | None = None
    rng_version: str = ""
    history_hash: str | None = None
    requested: int = 0                  # m of the request; 0 when the request is invalid
    suspended: list[Suspension] = field(default_factory=list)
    shortfall_reason: str | None = None  # set exactly when status is PARTIAL

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "tickets": [{"main": list(t.main), "second": t.second} for t in self.tickets],
            "applied_conditions": {k: v.to_dict() for k, v in self.applied_conditions.items()},
            "relaxation_log": [asdict(e) for e in self.relaxation_log],
            "previous_source": self.previous_source,
            "diagnostics": asdict(self.diagnostics),
            "seed": self.seed,
            "rng_version": self.rng_version,
            "history_hash": self.history_hash,
            "requested": self.requested,
            "suspended": [asdict(s) for s in self.suspended],
            "shortfall_reason": self.shortfall_reason,
        }


@dataclass
class PassCounts:
    """Pass counts of the enabled conditions (UI condition panel).

    `error` is None when counting completed; otherwise INVALID_REQUEST,
    DATA_UNAVAILABLE or UNKNOWN (time limit) and every count is empty.
    """
    error: Status | None = None
    total_count: int | None = None      # C(n, 6)
    pass_count_by_condition: dict[str, int] = field(default_factory=dict)  # each alone
    joint_count: int | None = None      # all enabled filters together, |F|
    messages: list[str] = field(default_factory=list)
    suspended: list[Suspension] = field(default_factory=list)  # left out of every count

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["error"] = self.error.value if self.error else None
        return out


def history_hash(history: Sequence[Draw]) -> str:
    text = "".join(
        f"{d.period},{d.date},{','.join(map(str, sorted(d.main)))},"
        f"{'' if d.extra is None else d.extra}\n"
        for d in history
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _numbers(value: Any, n: int, name: str) -> tuple[int, ...]:
    if not isinstance(value, (list, tuple)) or len(value) != PICK:
        raise RequestError(f"{name} must hold {PICK} integers")
    numbers = tuple(sorted(as_int(x, 1, n, name) for x in value))
    if len(set(numbers)) != PICK:
        raise RequestError(f"{name}: duplicated number")
    return numbers


def _chosen(value: Any, n: int, name: str) -> tuple[int, ...]:
    """A list of distinct numbers 1..n, ascending; empty or absent means none."""
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)) or len(value) > n:
        raise RequestError(f"{name} must be a list of at most {n} integers")
    numbers = tuple(sorted(as_int(x, 1, n, name) for x in value))
    if len(set(numbers)) != len(numbers):
        raise RequestError(f"{name}: duplicated number")
    return numbers


def _period_after(current: str, previous: str) -> bool:
    if current.isascii() and previous.isascii() and current.isdigit() and previous.isdigit():
        return int(current) > int(previous)
    return current > previous


def _draw(game: GameSpec, raw: Any, index: int) -> Draw:
    name = f"history[{index}]"
    if not isinstance(raw, Mapping) or set(raw) != {"period", "date", "main", "extra"}:
        raise RequestError(f"{name}: keys must be period, date, main, extra")
    period, day, extra = raw["period"], raw["date"], raw["extra"]
    if not isinstance(period, str) or not 0 < len(period) <= MAX_PERIOD_LENGTH or any(c in period for c in ",\r\n") \
            or not period.isprintable():
        raise RequestError(f"{name}.period must be 1-32 printable characters without commas")
    if not isinstance(day, str) or not _DATE.fullmatch(day):
        raise RequestError(f"{name}.date must be YYYY-MM-DD")
    try:
        date.fromisoformat(day)
    except ValueError as exc:
        raise RequestError(f"{name}.date is not a calendar date") from exc
    main = _numbers(raw["main"], game.n, f"{name}.main")
    if extra is not None:
        extra = as_int(extra, 1, game.extra_n, f"{name}.extra")
        if game.code == "L" and extra in main:
            raise RequestError(f"{name}.extra repeats a main number")
    return Draw(period, day, main, extra)


def parse_request(payload: Any) -> Request:
    """Validate a raw mapping into a Request; raises RequestError."""
    if not isinstance(payload, Mapping):
        raise RequestError("request must be an object")
    unknown = set(payload) - _REQUEST_KEYS
    if unknown:
        raise RequestError(f"{len(unknown)} unknown request field(s)")
    code = payload.get("game")
    if not isinstance(code, str) or code not in GAMES:
        raise RequestError('game must be "L" or "P"')
    game = GAMES[code]
    m = as_int(payload.get("m"), 1, 10**9, "m")
    h4 = as_bool(payload.get("h4_disjoint", True), "h4_disjoint")
    h6 = as_bool(payload.get("h6_second_disjoint", True), "h6_second_disjoint")
    if not h4 and m > MAX_TICKETS_WITHOUT_H4:
        raise RequestError(f"m must be <= {MAX_TICKETS_WITHOUT_H4} when h4_disjoint is off")
    mode = payload.get("mode", "auto_relax")
    if not isinstance(mode, str) or mode not in ("strict", "auto_relax"):
        raise RequestError('mode must be "strict" or "auto_relax"')

    raw_conditions = payload.get("conditions", {})
    if not isinstance(raw_conditions, Mapping) or set(raw_conditions) - set(CONDITION_IDS):
        raise RequestError("conditions: unknown condition ID or not an object")
    conditions = default_conditions(game)
    for cid, raw in raw_conditions.items():
        conditions[cid] = parse_condition(game, cid, raw)

    order = payload.get("relax_order")
    if order is None:
        order = DEFAULT_RELAX_ORDER
    elif not isinstance(order, (list, tuple)) or len(order) != len(DEFAULT_RELAX_ORDER) \
            or not all(isinstance(c, str) for c in order) or set(order) != set(DEFAULT_RELAX_ORDER):
        raise RequestError("relax_order must list each of S02..S14 exactly once")

    seed = payload.get("seed")
    if seed is not None:
        seed = as_int(seed, 0, 2**32 - 1, "seed")

    raw_history = payload.get("history", [])
    if not isinstance(raw_history, (list, tuple)):
        raise RequestError("history must be an array")
    history: list[Draw] = []
    for index, raw in enumerate(raw_history):
        draw = _draw(game, raw, index)
        if history and not _period_after(draw.period, history[-1].period):
            raise RequestError(f"history[{index}].period is duplicated or not increasing")
        history.append(draw)

    previous = payload.get("previous_draw")
    if previous is not None:
        if not isinstance(previous, Mapping) or set(previous) != {"main"}:
            raise RequestError("previous_draw must be {main: [...]} or null")
        previous = _numbers(previous["main"], game.n, "previous_draw.main")
    # "daily": previous_draw is the daily result page's; "none": no draw may stand as it
    came_from = payload.get("previous_from")
    if came_from is not None and (came_from, previous is None) not in (("daily", False),
                                                                      ("none", True)):
        raise RequestError('previous_from must be "daily" with a previous_draw, '
                           'or "none" without one')

    scope = payload.get("include_scope", "set")
    if not isinstance(scope, str) or scope not in INCLUDE_SCOPES:
        raise RequestError('include_scope must be "set" or "each"')
    include = _chosen(payload.get("include"), game.n, "include")
    exclude = _chosen(payload.get("exclude"), game.n, "exclude")
    second_pool = game.second_n or 0
    include_second = _chosen(payload.get("include_second"), second_pool, "include_second")
    exclude_second = _chosen(payload.get("exclude_second"), second_pool, "exclude_second")
    if set(include) & set(exclude) or set(include_second) & set(exclude_second):
        raise RequestError("a number cannot be both included and excluded")

    return Request(
        game=game, m=m, mode=mode, conditions=conditions, h4_disjoint=h4,
        h6_second_disjoint=h6, seed=seed, history=tuple(history), previous_draw=previous,
        node_limit=as_int(payload.get("node_limit", DEFAULT_NODE_LIMIT), 1, 10**12, "node_limit"),
        time_limit_ms=as_int(payload.get("time_limit_ms", DEFAULT_TIME_LIMIT_MS),
                             1, 10**9, "time_limit_ms"),
        relax_order=tuple(order),
        include=include, exclude=exclude, include_second=include_second,
        exclude_second=exclude_second, include_scope=scope, previous_from=came_from,
    )

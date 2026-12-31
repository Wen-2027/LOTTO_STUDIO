"""Statistics of the Lotto special number / Power second-zone number (D-025 Q7, Q9).

Pure functions of the drawn `extra` values; main numbers are never mixed in and
nothing here influences how tickets are picked. No prize checking or back-test.

Counting rules:
* A period whose `extra` is None is never filled in. It did draw, so it still
  occupies one place: in the window of the last W periods, in the length of an
  absence (gap) and between its two neighbours. It is reported in
  `missing_periods` and left out of every denominator.
* Frequency, hot / cold and the two rates use the window of the last W periods
  (W = 0: the full history). Neighbour and repeat rates divide by the number of
  adjacent period pairs, both inside the window and both with a value.
* A gap is the number of periods after the latest recorded appearance (0 = drawn
  in the latest period), over the full history supplied. A number never recorded
  has gap None (`never_seen`), not 0; it is listed in `overdue` once the history
  is at least theta periods long.
* Hot = first hot_n, cold = last cold_n of the order: count in the window
  descending, then most recently seen, then smaller number (as condition S06).
  They need W periods of history (20 when W = 0); otherwise they are None.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

from ..domain.conditions import S06_FULL_HISTORY, S06_MAX_W, S06_MIN_W, as_int
from ..domain.games import GAMES
from ..domain.models import Draw, RequestError, Status

MIN_FULL_PERIODS = 20


@dataclass(frozen=True)
class ExtraParams:
    W: int
    hot_n: int
    cold_n: int
    theta: int
    r: int


DEFAULT_EXTRA_PARAMS: dict[str, ExtraParams] = {
    "L": ExtraParams(W=50, hot_n=9, cold_n=14, theta=10, r=2),
    "P": ExtraParams(W=50, hot_n=2, cold_n=3, theta=10, r=1),
}


@dataclass
class ExtraStats:
    """`error` is None, INVALID_REQUEST, or DATA_UNAVAILABLE (no value in the window)."""
    error: Status | None = None
    messages: list[str] = field(default_factory=list)
    params: ExtraParams | None = None
    history_periods: int = 0           # all periods supplied
    history_missing: int = 0           # ... of which without a value
    window_periods: int = 0            # periods in the window
    sample_periods: int = 0            # ... with a value: the frequency denominator
    missing_periods: int = 0           # ... without a value
    first_period: str | None = None    # window bounds
    last_period: str | None = None
    first_date: str | None = None
    last_date: str | None = None
    frequency: dict[int, int] = field(default_factory=dict)
    gaps: dict[int, int | None] = field(default_factory=dict)
    never_seen: list[int] = field(default_factory=list)
    overdue: list[int] = field(default_factory=list)       # not seen for >= theta periods
    hot: list[int] | None = None
    cold: list[int] | None = None
    pair_count: int = 0                # adjacent period pairs, both with a value
    neighbour_hits: int = 0            # pairs with 1 <= |difference| <= r
    neighbour_rate: float | None = None
    repeat_hits: int = 0               # pairs with the same number
    repeat_rate: float | None = None

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["error"] = self.error.value if self.error else None
        return out


def _params(code: str, pool: int, overrides: Mapping[str, Any] | None) -> ExtraParams:
    values = asdict(DEFAULT_EXTRA_PARAMS[code])
    if overrides is not None:
        if not isinstance(overrides, Mapping) or set(overrides) - set(values):
            raise RequestError("params: only W, hot_n, cold_n, theta, r are allowed")
        values.update(overrides)
    window = as_int(values["W"], 0, S06_MAX_W, "W")
    if S06_FULL_HISTORY < window < S06_MIN_W:
        raise RequestError(f"W must be 0 (full history) or in [{S06_MIN_W}, {S06_MAX_W}]")
    hot_n = as_int(values["hot_n"], 1, pool - 1, "hot_n")
    cold_n = as_int(values["cold_n"], 1, pool - 1, "cold_n")
    if hot_n + cold_n > pool:
        raise RequestError(f"hot_n + cold_n must be <= {pool}")
    return ExtraParams(window, hot_n, cold_n, as_int(values["theta"], 1, 200, "theta"),
                       as_int(values["r"], 1, 5, "r"))


def _foreign(history: object, pool: int) -> bool:
    """True if the history is not parsed draws of this game's special number."""
    return not isinstance(history, (list, tuple)) or not all(
        isinstance(d, Draw) and (d.extra is None
                                 or type(d.extra) is int and 1 <= d.extra <= pool)
        for d in history)


def _counts_and_gaps(out: ExtraStats, p: ExtraParams, values: list[int | None],
                     known: list[int], numbers: range) -> None:
    """Frequency in the window; gaps, never seen and overdue over the whole history."""
    out.frequency = dict.fromkeys(numbers, 0)
    for value in known:
        out.frequency[value] += 1
    last_at = {v: i for i, v in enumerate(values) if v is not None}
    out.gaps = {x: len(values) - 1 - last_at[x] if x in last_at else None for x in numbers}
    out.never_seen = [x for x in numbers if x not in last_at]
    out.overdue = [x for x in numbers
                   if (len(values) if out.gaps[x] is None else out.gaps[x]) >= p.theta]


def _hot_cold(out: ExtraStats, p: ExtraParams, history: Sequence[Draw],
              values: list[int | None], numbers: range) -> None:
    """Hot and cold numbers, or why there are none."""
    need = MIN_FULL_PERIODS if p.W == S06_FULL_HISTORY else p.W
    if len(history) >= need:
        order = sorted(numbers, key=lambda x: (
            -out.frequency[x], len(values) if out.gaps[x] is None else out.gaps[x], x))
        out.hot, out.cold = order[:p.hot_n], order[-p.cold_n:]
    else:
        out.messages.append(f"hot/cold: needs {need} periods of history, got {len(history)}")


def _rates(out: ExtraStats, p: ExtraParams, drawn: list[int | None]) -> None:
    """Neighbour and repeat rates of adjacent periods of the window."""
    pairs = [(a, b) for a, b in zip(drawn, drawn[1:]) if a is not None and b is not None]
    out.pair_count = len(pairs)
    out.neighbour_hits = sum(1 <= abs(a - b) <= p.r for a, b in pairs)
    out.repeat_hits = sum(a == b for a, b in pairs)
    if pairs:
        out.neighbour_rate = out.neighbour_hits / len(pairs)
        out.repeat_rate = out.repeat_hits / len(pairs)


def extra_statistics(history: Sequence[Draw], game: str,
                     params: Mapping[str, Any] | None = None) -> ExtraStats:
    """Statistics over `parse_request(...).history`. Never raises on bad input.

    `params` overrides any of W, hot_n, cold_n, theta, r of DEFAULT_EXTRA_PARAMS[game].
    """
    if not isinstance(game, str) or game not in GAMES:
        return ExtraStats(Status.INVALID_REQUEST, ['game must be "L" or "P"'])
    pool = GAMES[game].extra_n
    try:
        p = _params(game, pool, params)
    except RequestError as exc:
        return ExtraStats(Status.INVALID_REQUEST, [str(exc)])
    if _foreign(history, pool):
        return ExtraStats(Status.INVALID_REQUEST,
                          [f"history must be parsed draws with extra in 1..{pool} or None"])

    values = [d.extra for d in history]
    window = history if p.W == S06_FULL_HISTORY else history[-p.W:]
    drawn = [d.extra for d in window]
    known = [v for v in drawn if v is not None]
    out = ExtraStats(
        params=p, history_periods=len(history), history_missing=values.count(None),
        window_periods=len(window), sample_periods=len(known),
        missing_periods=len(window) - len(known))
    if window:
        out.first_period, out.first_date = window[0].period, window[0].date
        out.last_period, out.last_date = window[-1].period, window[-1].date
    if not known:
        out.error = Status.DATA_UNAVAILABLE
        out.messages.append("no period in the window has a value")
        return out

    numbers = range(1, pool + 1)
    _counts_and_gaps(out, p, values, known, numbers)
    _hot_cold(out, p, history, values, numbers)
    _rates(out, p, drawn)
    return out

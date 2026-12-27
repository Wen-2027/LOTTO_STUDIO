"""Exclusion research that only works on the new periods (T-83; ARCHITECTURE 6.9).

A rule's mask for one period depends on at most the WINDOW draws before it:
    X01 runs (<= 6), X02, X03, X04, X09 look back a few periods;
    X06 and X07 ask whether a gap reaches a level <= WINDOW, true or false alike whether a
    number unseen in the window is counted as gap = WINDOW or its real, larger gap;
    X05 and X10 rank at most 6 numbers, and any full window holds at least 6 numbers with
    appearances, so numbers ranked there were all seen inside it.
So the rows of new periods are computed from the last WINDOW known draws plus the new ones
and are identical to a full recompute. Giving way (6.8) is decided period by period, so it
extends the same way. The summaries are sums over the stored counts.

A history whose beginning differs from the stored one (a gap filled, a row corrected) is
rebuilt from the start. The state holds draws, so it lives only where the data may: one
session's memory (D-081), never on disk and never shared.

Cost of one new period: O(rules * WINDOW * n), whatever the length of the history.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Sequence

import numpy as np

from ..domain.games import GAMES
from ..domain.models import Draw
from .exclusion import excluded, registered
from .metrics import dropped_by_period

WINDOW = 100


@dataclass(frozen=True)
class State:
    game: str
    draws: tuple[Draw, ...]
    masks: np.ndarray                  # [rule, period, number - 1], registration order
    dropped: dict[int, np.ndarray] = field(default_factory=dict)  # m -> [rule, period]


def empty(game: str) -> State:
    return State(game, (), np.zeros((len(registered(game)), 0, GAMES[game].n), dtype=bool))


def extend(state: State, new: Sequence[Draw]) -> State:
    """`new` follows state.draws in the same gap-free segment."""
    new = tuple(new)
    if not new:
        return state
    window = state.draws[-WINDOW:] + new
    rows = np.stack([excluded(state.game, rule, window)[-len(new):]
                     for rule in registered(state.game)])
    return replace(state, draws=state.draws + new,
                   masks=np.concatenate([state.masks, rows], axis=1))


def update(state: State | None, game: str, draws: Sequence[Draw]) -> State:
    """The state for `draws`, reusing `state` when its history is the beginning of them."""
    draws = tuple(draws)
    if (state is None or state.game != game
            or draws[:len(state.draws)] != state.draws):
        state = empty(game)
    return extend(state, draws[len(state.draws):])


def with_relaxation(state: State, m: int) -> State:
    """The state with the giving-way rows of m tickets filled in for every period."""
    done = state.dropped.get(m)
    start = 0 if done is None else done.shape[1]
    if done is not None and start == len(state.draws):
        return state
    rows = dropped_by_period(state.game, m, registered(state.game), state.masks[:, start:])
    if done is not None:
        rows = np.concatenate([done, rows], axis=1)
    return replace(state, dropped={**state.dropped, m: rows})

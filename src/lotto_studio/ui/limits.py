"""Largest ticket count the input accepts for the current switches (SPEC 2)."""
from __future__ import annotations

from ..domain.games import PICK, GameSpec
from ..domain.models import MAX_TICKETS_WITHOUT_H4

DEFAULT_TICKETS = 5


def ticket_cap(game: GameSpec, h4: bool, h6: bool) -> int:
    cap = game.n // PICK if h4 else MAX_TICKETS_WITHOUT_H4
    return min(cap, game.second_n) if game.second_n and h6 else cap

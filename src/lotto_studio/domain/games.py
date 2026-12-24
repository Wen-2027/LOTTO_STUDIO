"""Game constants (SPEC 0)."""
from __future__ import annotations

from dataclasses import dataclass

PICK = 6  # first-zone numbers per ticket, both games


@dataclass(frozen=True)
class GameSpec:
    code: str
    n: int            # first-zone pool is 1..n
    second_n: int     # player-chosen second zone 1..second_n; 0 = none
    extra_n: int      # range of the drawn special / second number in history
    sum_default: tuple[int, int]
    cmax_default: int
    tau_default: int  # S05: numbers above tau are "big"

    @property
    def sum_bounds(self) -> tuple[int, int]:
        """Smallest and largest possible ticket sum."""
        return sum(range(1, PICK + 1)), sum(range(self.n - PICK + 1, self.n + 1))


GAMES: dict[str, GameSpec] = {
    "L": GameSpec("L", 49, 0, 49, (110, 190), 12, 24),
    "P": GameSpec("P", 38, 8, 8, (85, 150), 18, 19),
}

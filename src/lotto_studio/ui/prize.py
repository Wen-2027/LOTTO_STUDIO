"""Compare the user's tickets with a draw the user typed in. No Streamlit, no data access.

Only hit counts are reported: the tier rules are NOT VERIFIED (SPEC 4).
"""
from __future__ import annotations

from typing import Sequence

import numpy as np

from ..domain.games import GAMES, PICK
from .records import Record

# name of the drawn number that is not part of the first zone
EXTRA_NAMES = {"L": "特別號", "P": "第二區"}
TIER_UNVERIFIED = "獎級規則尚未驗證"


def draw_problem(game: str, main: Sequence[int], extra: int | None) -> str | None:
    """Why the typed draw cannot be used yet; None when it is complete and legal."""
    spec = GAMES[game]
    if len(main) != PICK or len(set(main)) != PICK or not all(1 <= x <= spec.n for x in main):
        return f"第一區需要 {PICK} 個 1～{spec.n} 且不重複的號碼（已選 {len(main)} 個）。"
    if extra is None or not 1 <= extra <= spec.extra_n:
        return f"請選擇{EXTRA_NAMES[game]}。"
    if game == "L" and extra in main:
        return "特別號不可與第一區號碼重複。"
    return None


def match(game: str, records: Sequence[Record], main: Sequence[int],
          extra: int) -> tuple[list[int], list[bool]]:
    """Per record of `game`: first-zone hit count, and whether the extra number was hit.

    大樂透: the special number is among the ticket's six. 威力彩: second zone equal.
    """
    if problem := draw_problem(game, main, extra):
        raise ValueError(problem)
    if not records:
        return [], []
    tickets = np.array([r["main"] for r in records], dtype=np.int16)
    hits = np.isin(tickets, np.array(main, dtype=np.int16)).sum(axis=1)
    if game == "L":
        bonus = (tickets == extra).any(axis=1)
    else:
        bonus = np.array([r["second"] for r in records], dtype=np.int16) == extra
    return hits.tolist(), bonus.tolist()

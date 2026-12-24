"""Compare the user's tickets with a draw the user typed in. No Streamlit, no data access.

Tier names are given only when the typed period has a verified prize table (SPEC 4.2);
otherwise the hit counts stand alone. The period is never guessed.
"""
from __future__ import annotations

import re
from typing import Sequence

import numpy as np

from ..domain.games import GAMES, PICK
from ..domain.prizes import NO_PRIZE, TABLES, grade, prize_table, tier_name
from .records import Record

# name of the drawn number that is not part of the first zone
EXTRA_NAMES = {"L": "特別號", "P": "第二區"}
TIER_UNVERIFIED = "獎級規則尚未驗證"
NOT_WON = "未中獎"
PERIOD_FORMAT = "9 位半形數字：民國年 3 碼＋當年序號 6 碼"
_PERIOD = re.compile(r"[0-9]{3}(?!000000)[0-9]{6}")


def read_period(text: str) -> tuple[str | None, str | None]:
    """(period, None), (None, None) when left empty, or (None, what is wrong)."""
    text = text.strip()
    if not text:
        return None, None
    if not _PERIOD.fullmatch(text):
        return None, f"期別格式不正確，需要 {PERIOD_FORMAT}（序號不可全為 0）。"
    return text, None


def unverified_reason(game: str, text: str) -> str | None:
    """Why no tier can be named for this input; None when a verified table covers it."""
    period, problem = read_period(text)
    if period is None:
        return "期別格式不正確。" if problem else "未輸入開獎期別，無法判斷適用哪一版獎級表。"
    if prize_table(game, period) is not None:
        return None
    covered = [t for t in TABLES if t.game == game]
    first, last = covered[0].first_period, covered[-1].last_period
    if int(period) < int(first):
        return f"期別 {period} 早於已核實範圍（{first}～{last}），該期間的獎級表未核實。"
    reason = f"期別 {period} 晚於已核實範圍（{first}～{last}）"
    return reason + ("；113 年起的獎級表尚未核實。" if int(period[:3]) >= 113 else "，該期間的獎級表未核實。")


def tier_labels(game: str, text: str, hits: Sequence[int], bonus: Sequence[bool]) -> list[str]:
    """One label per ticket: tier name, not won, or unverified."""
    if unverified_reason(game, text) is not None:
        return [TIER_UNVERIFIED] * len(hits)
    period = text.strip()
    ranks = grade(game, period, np.asarray(hits, dtype=np.int8), np.asarray(bonus, dtype=bool))
    names = {r: NOT_WON if r == NO_PRIZE else tier_name(game, period, r)
             for r in np.unique(ranks).tolist()}
    return [names[r] for r in ranks.tolist()]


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

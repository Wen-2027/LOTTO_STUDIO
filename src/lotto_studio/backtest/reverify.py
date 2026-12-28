"""Re-verification of what was rated 證據成立 (T-157; ARCHITECTURE 6.3-6.5). Describes history
only: nothing here changes a selection, switches a rule on or changes a ticket's chance.

Flow
    1. A rule (6.2) or condition (6.6) is rated 證據成立.
    2. It is appended to REGISTERED, with the date of that day, in a reviewed change. It is
       then a new combination: it takes the next number j, shared by both games and by
       anything added after the 81 registered tests, and the threshold 40 * 2^j.
    3. `review` rates it over the draws after that date only. What it excludes or keeps in
       those periods is still worked out from the whole history before each of them.
    4. As soon as it reaches the line of 6.4 there (1/M' at the retirement effect reaches 20),
       it is demoted to 已淘汰 (`standing`), however few the triggers (T-171; derivation and
       premises in ARCHITECTURE 6.5.1). 1/M' is a running maximum, so a later fall does not
       undo it. 證據成立 over the later periods still needs the 100 triggers of 6.5.

Why the error stays bounded
    The date is chosen from draws up to it, the later draws are independent of them under H0,
    and M over the later periods is again a martingale from 1: given the past,
    P(ever M >= c_j) <= 1/c_j. j is fixed at registration, so over all entries the chance of
    any false 證據成立 is at most sum_j 1/(40 * 2^j) = 1/40; with 81/3240 = 1/40 for the
    registered tests, at most 1/20. This needs a date no earlier than the last draw seen, and
    an entry that is never removed, moved or edited (its j would be handed out again).
"""
from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass, replace
from datetime import date
from typing import Container, Iterable, Sequence

from ..domain.conditions import CONDITION_IDS
from ..domain.games import GAMES
from ..domain.models import Draw
from . import condition_ratio, cooccurrence, exclusion


@dataclass(frozen=True)
class Entry:
    game: str
    item: exclusion.Rule | str  # an exclusion rule, or a condition ID
    registered: str             # ISO date of registration; only draws after it count


# Append only, one line per registration, never removed or edited: j is the position, from 1.
# Empty: nothing has been registered.
REGISTERED: tuple[Entry, ...] = ()


def threshold(j: int) -> float:
    """c_j = 40 * 2^j: the j-th later test gets alpha = 0.025 * 2^-j (6.3)."""
    if j < 1:
        raise ValueError("j starts at 1")
    return 40.0 * 2 ** j


@dataclass(frozen=True)
class Review:
    entry: Entry
    j: int
    finding: exclusion.Finding  # over the later periods only, against threshold(j)

    @property
    def demoted(self) -> bool:
        return self.finding.rating == exclusion.RETIRED


def check_registry(registry: Sequence[Entry]) -> None:
    last = date.min
    for entry in registry:
        if entry.game not in GAMES:
            raise ValueError("unknown game in the registry")
        known = (CONDITION_IDS if isinstance(entry.item, str)
                 else exclusion.registered(entry.game))
        if entry.item not in known:
            raise ValueError("unknown rule or condition in the registry")
        day = date.fromisoformat(entry.registered)
        if day.isoformat() != entry.registered or day < last:
            raise ValueError("registry dates must be YYYY-MM-DD and never go back")
        last = day


def first_later(dates: Sequence[str], registered: str) -> int:
    """Where the periods that count begin in ascending ISO dates: after the day of
    registration; a draw of that day does not count."""
    return bisect_right(dates, registered)


def finding_of(game: str, test: exclusion.Tally | condition_ratio.Running,
               at: float) -> exclusion.Finding:
    """What a re-verification rates from its totals (6.5.1). `worst` is the running maximum
    of -log M' at the retirement effect: once on the line of 6.4 it is 已淘汰, also under the
    minimum of triggers that `finding` asks for before it rates anything."""
    found = (test.finding(game, at) if isinstance(test, exclusion.Tally)
             else test.finding(at))
    if test.worst >= math.log(exclusion.RETIRE_AT):
        return replace(found, rating=exclusion.RETIRED)
    return found


def _assess(entry: Entry, parts: Sequence[Sequence[Draw]], at: float) -> exclusion.Finding:
    """The sequential test of one entry over the periods after its date, segment by segment."""
    game, item = entry.game, entry.item
    rule_test = not isinstance(item, str)
    test = exclusion.Tally() if rule_test else condition_ratio.Running(item)
    for part in parts:
        start = first_later([draw.date for draw in part], entry.registered)
        if start == len(part):
            continue
        if rule_test:
            h, k = exclusion.outcome(exclusion.excluded(game, item, part),
                                     exclusion.appearances(game, part))
            test.add(game, h[start:], k[start:])
        else:
            series = (cooccurrence.observe(game, part, start=start) if item == "S13" else
                      condition_ratio.observe(game, part, (item,), start=start)[item])
            test.add(game, condition_ratio.Series(series.passed[start:], series.share[start:]))
    return finding_of(game, test, at)


def review(game: str, parts: Sequence[Sequence[Draw]],
           registry: Sequence[Entry] = REGISTERED,
           items: Container[exclusion.Rule | str] | None = None) -> list[Review]:
    """The entries of one game over `parts` (its verified gap-free segments, oldest first,
    the whole history), only those of `items` if given. The numbers j come from the whole
    registry."""
    check_registry(registry)
    return [Review(entry, j, _assess(entry, parts, threshold(j)))
            for j, entry in enumerate(registry, 1)
            if entry.game == game and (items is None or entry.item in items)]


def standing(rating: str, later: Iterable[str]) -> str:
    """The rating to show, given the ratings of the item's re-verifications: any one that
    reached the line of 6.4 demotes it; nothing else changes it."""
    return exclusion.RETIRED if exclusion.RETIRED in later else rating

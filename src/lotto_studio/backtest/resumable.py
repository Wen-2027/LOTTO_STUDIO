"""A long back-test judged in batches (T-83; SPEC 6.2).

The judged range [warmup, stop) is fixed before the first period. A batch judges the next
periods one at a time until its period or time bound; each period reads only the draws
before it and takes its seed from (base seed, period), so the split changes no ticket
(a period stopped by the wall clock is not reproducible, batched or not).

No optional stopping: there is no result to assess before the range is complete.

A run is bound to the settings, the range, the history hash and the code; a partial run
that no longer matches is discarded. It holds tickets and hits of judged periods, which
give away draws (D-081): one session's memory only, never a file.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from .research_state import code_digest
from .walk import Backtest, PeriodResult


def code_version() -> str:
    """research_state.code_digest (domain, engine, numpy) and the walk itself."""
    walk = Path(__file__).with_name("walk.py").read_bytes()
    return hashlib.sha256(code_digest().encode() + walk).hexdigest()


def run_identity(game: str, strategy: str, settings: dict[str, Any], warmup: int, stop: int,
                 history_hash: str) -> str:
    """`settings` include the seed."""
    return json.dumps([game, strategy, settings, warmup, stop, history_hash, code_version()],
                      sort_keys=True)


@dataclass
class LongRun:
    game: str
    strategy: str
    settings: dict[str, Any]
    warmup: int
    stop: int
    history_hash: str                  # of the whole segment
    segment: tuple[str, str]
    identity: str = ""
    periods: list[PeriodResult] = field(default_factory=list)  # judged so far, in order
    statuses: Counter[str] = field(default_factory=Counter)    # of the engine
    outcome: dict[str, Any] | None = None  # the page's assessment, made once when complete
    # the page's own, kept here so that they go whenever the run goes (D-081)
    start: bool = False       # just started: the next script batches it
    asking: bool = False      # a discard waits to be confirmed
    refused: str = ""         # why the walk refused it: to be told, then dropped
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not 0 <= self.warmup < self.stop:
            raise ValueError("need 0 <= warmup < stop")
        self.identity = run_identity(self.game, self.strategy, self.settings, self.warmup,
                                     self.stop, self.history_hash)

    @property
    def total(self) -> int:
        return self.stop - self.warmup

    @property
    def done(self) -> int:
        return len(self.periods)

    @property
    def complete(self) -> bool:
        return self.done == self.total

    def backtest(self) -> Backtest:
        """The finished walk; refused while any period of the range is missing."""
        if not self.complete:
            raise ValueError("the range is not complete: nothing to assess yet")
        return Backtest(self.game, self.history_hash, self.segment, self.warmup,
                        list(self.periods))


def run_batch(run: LongRun,
              judge: Callable[[int], tuple[list[PeriodResult], Mapping[str, int]]], limit: int,
              budget_s: float, tick: Callable[[int], None] = lambda _: None) -> None:
    """One batch: at most `limit` further periods, the time checked between periods.

    `judge(t)` gives the result of segment index t alone and the engine statuses it added.
    Each is kept before `tick` is told, so a batch that is interrupted there loses nothing.
    Streamlit starts a new script before the old one has stopped, so two batches can reach
    one period: whoever comes second keeps nothing of it.
    """
    deadline = time.monotonic() + budget_s
    for _ in range(limit):
        at = run.done
        if at >= run.total:
            break
        periods, statuses = judge(run.warmup + at)
        with run.lock:
            if run.done == at:
                run.periods.extend(periods)
                run.statuses.update(statuses)
        tick(run.done)
        if time.monotonic() > deadline:
            break


def review(runs: dict[str, LongRun], game: str, identity: str | None,
           history_hash: str) -> LongRun | None:
    """Drops this game's run if it no longer belongs here; returns a dropped partial one.

    Other data: any run goes. Other settings, range or code (`identity`; None: the inputs
    name no range): a partial run goes, a finished one stays to be shown as an earlier one.
    """
    run = runs.get(game)
    if run is None:
        return None
    other_data = run.history_hash != history_hash
    other_inputs = identity is not None and run.identity != identity
    if not (other_data or (other_inputs and not run.complete)):
        return None
    del runs[game]
    return None if run.complete else run

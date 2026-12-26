"""The ``not_before`` floor of the app, whose disk does not last (T-81, D-063).

A fixed minimum time from its settings, raised in the process only, and only by a
bundle whose signature held (bundle.open_plain). Nothing is written.
"""
from __future__ import annotations

import threading

from .bundle import BundleError, parse_time

_FLOOR_LOCK = threading.Lock()  # Streamlit sessions are threads of one process
# No real bundle is older. An earlier minimum is a mistake, such as the year 0115 of
# Windows' ROC calendar, that would let every old bundle in.
EARLIEST_MINIMUM = "2026-12-01T00:00:00Z"


class BadMinTime(BundleError):
    """The fixed minimum time is missing or badly formed."""


class MemoryFloor:
    """The later of a fixed minimum time and the newest bundle this process accepted.
    A restart forgets the latter: only the minimum then keeps an old bundle out."""

    newest = ""  # one for all sessions of the process; only moves forward

    def __init__(self, minimum: str) -> None:
        try:
            parse_time(minimum, "not_before")
        except ValueError:
            raise BadMinTime("no usable minimum time") from None
        if minimum < EARLIEST_MINIMUM:
            raise BadMinTime("the minimum time is before any bundle could exist")
        self.minimum = minimum

    def read(self) -> str:
        with _FLOOR_LOCK:
            return max(self.minimum, MemoryFloor.newest)

    def advance(self, created_at: str) -> None:
        with _FLOOR_LOCK:
            MemoryFloor.newest = max(MemoryFloor.newest, created_at)

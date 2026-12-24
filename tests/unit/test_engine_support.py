"""Shared helpers for the engine tests (no test cases here).

History produced here is ABSTRACT TEST INPUT: an arithmetic pattern with
1900-01-xx style dates and "ABSTRACT-" periods. It is not draw data.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.domain import CONDITION_IDS  # noqa: E402


def abstract_history(count: int, n: int = 38) -> list[dict]:
    """Patterned abstract test input, never to be presented as draw records."""
    return [
        {
            "period": f"ABSTRACT-{i:05d}",
            "date": (date(1900, 1, 1) + timedelta(days=i)).isoformat(),
            "main": [(i * 5 + i // 7 + 7 * j) % n + 1 for j in range(6)],
            "extra": None,
        }
        for i in range(count)
    ]


ABSTRACT_PREVIOUS = {"main": [1, 2, 3, 4, 5, 6]}


def only(**enabled: dict) -> dict:
    """Conditions mapping with everything off except the given ID=params."""
    out: dict = {cid: {"enabled": False} for cid in CONDITION_IDS}
    for cid, params in enabled.items():
        out[cid] = {"enabled": True, "params": params}
    return out

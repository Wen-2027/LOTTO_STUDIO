"""Shared helpers for the engine and statistics tests (no test cases here).

History produced here is ABSTRACT TEST INPUT: arithmetic or seeded pseudo-random
patterns with 1900-xx-xx style dates and "ABSTRACT-" periods. It is not draw data.
"""
from __future__ import annotations

import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.domain import CONDITION_IDS  # noqa: E402

# conditions that need the previous draw or history
DATA_CONDITIONS = ("S01", "S06", "S07", "S13", "S14")


def _record(i: int, main: list[int], extra: int | None) -> dict:
    return {"period": f"ABSTRACT-{i:05d}",
            "date": (date(1900, 1, 1) + timedelta(days=i)).isoformat(),
            "main": main, "extra": extra}


def abstract_history(count: int, n: int = 38) -> list[dict]:
    """Patterned abstract test input, never to be presented as draw records."""
    return [_record(i, [(i * 5 + i // 7 + 7 * j) % n + 1 for j in range(6)], None)
            for i in range(count)]


def abstract_random_history(count: int, n: int = 38, seed: int = 1) -> list[dict]:
    """Seeded pseudo-random abstract test input, never to be presented as draw records."""
    rng = random.Random(seed)
    return [_record(i, rng.sample(range(1, n + 1), 6), None) for i in range(count)]


ABSTRACT_PREVIOUS = {"main": [1, 2, 3, 4, 5, 6]}


def only(**enabled: dict) -> dict:
    """Conditions mapping with everything off except the given ID=params."""
    out: dict = {cid: {"enabled": False} for cid in CONDITION_IDS}
    for cid, params in enabled.items():
        out[cid] = {"enabled": True, "params": params}
    return out


def locked(conditions: dict, *ids: str) -> dict:
    """Copy of `conditions` with the given IDs locked."""
    return {**conditions, **{cid: {**conditions.get(cid, {}), "locked": True} for cid in ids}}

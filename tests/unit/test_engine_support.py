"""Shared helpers for the engine tests (no test cases here).

No history and no previous draw is built here or anywhere in the tests (D-086): the engine is
tested without data, where the conditions that need it are suspended.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.domain import CONDITION_IDS  # noqa: E402

# conditions that need the previous draw or history
DATA_CONDITIONS = ("S01", "S06", "S07", "S13", "S14")


def only(**enabled: dict) -> dict:
    """Conditions mapping with everything off except the given ID=params."""
    out: dict = {cid: {"enabled": False} for cid in CONDITION_IDS}
    for cid, params in enabled.items():
        out[cid] = {"enabled": True, "params": params}
    return out


def locked(conditions: dict, *ids: str) -> dict:
    """Copy of `conditions` with the given IDs locked."""
    return {**conditions, **{cid: {**conditions.get(cid, {}), "locked": True} for cid in ids}}

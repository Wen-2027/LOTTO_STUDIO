"""Outputs pinned for one rng_version: a speed change must not move them. Abstract input only.

The digests were recorded with the engine as it was before the T-50 speed work. A change
that moves one of them changes what a stored seed reproduces and needs a new rng_version.
"""
from __future__ import annotations

import hashlib
import json
import time
import unittest

from test_engine_support import abstract_random_history, only

from lotto_studio.domain import parse_request
from lotto_studio.engine import api, count_passes, generate
from lotto_studio.engine.context import build_context
from lotto_studio.engine.sampler import CandidateBuilder

PINNED_VERSION = "numpy-2.5.3/PCG64/engine-4"
HISTORY = {"L": abstract_random_history(600, 49, seed=11),
           "P": abstract_random_history(600, 38, seed=12)}
NARROW = only(S02={"range": [3, 3]}, S03={"range": [120, 120]}, S04={"c": 1}, S08={},
              S09={}, S10={}, S11={}, S12={}, S14={"range": [0, 1]})
TIGHT = {"S01": {"params": {"r": 5, "beta": 4, "beta_prev": 2.5}},
         "S08": {"params": {"range": [8, 10]}}, "S09": {"params": {"M": 1}},
         "S10": {"params": {"u": 2, "v": 4}}, "S13": {"params": {"cmax": 14}}}


def _case(game: str, **extra: object) -> dict:
    return {"game": game, "m": 5, "seed": 12345, "history": HISTORY[game],
            "time_limit_ms": 600_000, **extra}


CASES: dict[str, dict] = {
    "weilicai, defaults": _case("P"),
    "weilicai, relaxed": _case("P", conditions=NARROW),
    "weilicai, tight": _case("P", conditions=TIGHT),
    "lotto, defaults": _case("L"),
    "lotto, tight": _case("L", conditions=TIGHT),
}


def digest(payload: dict) -> str:
    """Response, candidate set (rows and buckets) and pass counts of one request."""
    response = generate(payload).to_dict()
    del response["rng_version"]
    request = parse_request(payload)
    candidate = CandidateBuilder(build_context(request)).build(request.conditions,
                                                              time.monotonic() + 600)
    counted = count_passes({k: v for k, v in payload.items() if k != "seed"}).to_dict()
    out = hashlib.sha256(json.dumps([response, counted, candidate.counts, candidate.weights],
                                    sort_keys=True).encode())
    for rows in (*candidate.bits, *candidate.buckets):
        out.update(rows.tobytes())
    return out.hexdigest()


EXPECTED: dict[str, str] = {
    "weilicai, defaults": "b9c2fcada98bd407bdeeb1e6b95e89e058967febf623b282b953a95d200f7516",
    "weilicai, relaxed": "74a9348d0d5b4cb8fccabd9e957869ccbae1350e0a434139a75fa2e6d02595e9",
    "weilicai, tight": "0ebdc029d4a9bfa37288b35df0f7735e0ac66bfc0efff4645c79f3f00058abf3",
    "lotto, defaults": "4f9911354b09df1ce30e7e34a744709a70caebdeb042aff44b761be913539331",
    "lotto, tight": "02503876d5f5e3980f0ea781a0b43571b5fb91c25d74876d1c13f293586dacfd",
}


@unittest.skipUnless(api.RNG_VERSION == PINNED_VERSION, "digests belong to another rng_version")
class GoldenTest(unittest.TestCase):
    def test_outputs_are_bit_identical(self) -> None:
        for name, payload in CASES.items():
            with self.subTest(case=name):
                self.assertEqual(digest(payload), EXPECTED[name])


if __name__ == "__main__":
    unittest.main()

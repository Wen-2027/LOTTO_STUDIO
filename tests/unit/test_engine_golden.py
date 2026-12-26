"""Outputs pinned for one rng_version: a speed change must not move them. No draw records.

Without history or a previous draw the data conditions are suspended, so only the other
conditions are pinned. The digests were recorded with the engine as it was before the T-50
speed work. A change that moves one of them changes what a stored seed reproduces and needs
a new rng_version.
"""
from __future__ import annotations

import hashlib
import json
import time
import unittest

from test_engine_support import only

from lotto_studio.domain import parse_request
from lotto_studio.engine import api, count_passes, generate
from lotto_studio.engine.context import build_context
from lotto_studio.engine.sampler import CandidateBuilder

PINNED_VERSION = "numpy-2.5.3/PCG64/engine-4"
NARROW = only(S02={"range": [3, 3]}, S03={"range": [120, 120]}, S04={"c": 1}, S08={},
              S09={}, S10={}, S11={}, S12={})
TIGHT = {"S08": {"params": {"range": [8, 10]}}, "S09": {"params": {"M": 1}},
         "S10": {"params": {"u": 2, "v": 4}}}


def _case(game: str, **extra: object) -> dict:
    return {"game": game, "m": 5, "seed": 12345, "time_limit_ms": 600_000, **extra}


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
    "weilicai, defaults": "16ce69002a7b1bed4a42aa7b1009c7afbddee4ee9f451b757064b84c6b1fbd88",
    "weilicai, relaxed": "9b9f855e623ca6c222335d8564f0eaab78d24f97b6d595b1d3db9d1e812f1a2d",
    "weilicai, tight": "bbe33b48fc5ab6bcdc4977437b2c4d2a91676c27aeb3d8b048aa076b0eabb3d0",
    "lotto, defaults": "e406a812b81152c048743a1d97b4fa5dc31d6ebd256161195b0cc651c728d73a",
    "lotto, tight": "3f07e7474d712ede340673eb74d570f4c9fd28128f05beca89c2bdda23726755",
}


@unittest.skipUnless(api.RNG_VERSION == PINNED_VERSION, "digests belong to another rng_version")
class GoldenTest(unittest.TestCase):
    def test_outputs_are_bit_identical(self) -> None:
        for name, payload in CASES.items():
            with self.subTest(case=name):
                self.assertEqual(digest(payload), EXPECTED[name])


if __name__ == "__main__":
    unittest.main()

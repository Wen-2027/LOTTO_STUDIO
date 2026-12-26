"""Personal settings file: round trip of what the product writes, and altered copies (D-089).

Hand-written files and a stand-in session are not made up; the checks that needed them are
preserved, not run, under the pending register.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.domain import DEFAULT_RELAX_ORDER, parse_request  # noqa: E402
from lotto_studio.ui.profile import (MAX_BYTES, ProfileError, build_profile,  # noqa: E402
                                     parse_profile)

ORDER = ["S03", *(c for c in DEFAULT_RELAX_ORDER if c != "S03")]


def written(game: str = "P") -> str:
    """A settings file made by the product from a real request's settings."""
    request = parse_request({"game": game, "m": 3, "mode": "strict", "h4_disjoint": False,
                             "relax_order": ORDER})
    conditions = {c: s.to_dict() for c, s in request.conditions.items()}
    return build_profile(game, request.mode, request.m, request.h4_disjoint,
                         request.h6_second_disjoint, conditions, request.relax_order)


class ProfileFileTest(unittest.TestCase):
    def test_round_trip(self) -> None:
        for game in ("L", "P"):
            with self.subTest(game=game):
                text = written(game)
                request = parse_profile(text.encode())
                conditions = {c: s.to_dict() for c, s in request.conditions.items()}
                again = build_profile(game, request.mode, request.m, request.h4_disjoint,
                                      request.h6_second_disjoint, conditions, request.relax_order)
                self.assertEqual(again, text)
                self.assertEqual(json.loads(text)["relax_order"], ORDER)

    def test_chosen_numbers_travel_in_a_version_2_file(self) -> None:
        manual = {"include": [3, 17], "exclude": [1, 2], "include_second": [4],
                  "include_scope": "each"}
        request = parse_request({"game": "P", "m": 1, **manual})
        conditions = {c: s.to_dict() for c, s in request.conditions.items()}
        text = build_profile("P", request.mode, 1, True, True, conditions, request.relax_order,
                             manual)
        self.assertEqual(json.loads(text)["version"], 2)
        back = parse_profile(text.encode("utf-8"))
        self.assertEqual((back.include, back.exclude, back.include_second, back.include_scope),
                         ((3, 17), (1, 2), (4,), "each"))
        # nothing chosen: the file is the version 1 file of before; a version 1 file may not
        # carry chosen numbers
        self.assertEqual(json.loads(written())["version"], 1)
        with self.assertRaises(ProfileError):
            parse_profile(json.dumps({**json.loads(text), "version": 1}).encode("utf-8"))

    def test_an_altered_real_file_is_refused(self) -> None:
        data = written().encode()
        for name, altered in (("cut", data[:-2]), ("too big", data + b" " * MAX_BYTES),
                              ("doubled", data + data)):
            with self.subTest(name=name), self.assertRaises(ProfileError):
                parse_profile(altered)


if __name__ == "__main__":
    unittest.main()

"""Record export / import of really generated candidate tickets (D-089).

No record or file is written by hand; the checks that needed them are preserved, not run,
under the pending register.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.domain import DEFAULT_RELAX_ORDER  # noqa: E402
from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.ui.records import (MAX_BYTES, from_result, parse_upload,  # noqa: E402
                                     to_csv, to_json)


def made(**extra: object) -> list[dict]:
    request = {"game": "P", "m": 2, "mode": "strict", "h4_disjoint": True,
               "h6_second_disjoint": True, "seed": 3, **extra}
    response = generate(request)
    assert response.tickets
    return from_result(request, response)


class RecordsTest(unittest.TestCase):
    def test_round_trips(self) -> None:
        records = made()
        loaded, errors = parse_upload("a.json", to_json(records).encode())
        self.assertEqual((loaded, errors), (records, []))
        loaded, errors = parse_upload("a.csv", to_csv(records).encode("utf-8-sig"))
        self.assertEqual(errors, [])
        self.assertEqual(loaded, [{**r, "settings": None} for r in records])
        self.assertEqual(len(json.loads(to_json(records))["settings"]), 1)

    def test_settings_keep_the_relax_order(self) -> None:
        order = ["S03", *(c for c in DEFAULT_RELAX_ORDER if c != "S03")]
        loaded, errors = parse_upload("a.json", to_json(made(relax_order=order)).encode())
        self.assertEqual((errors, loaded[0]["settings"]["relax_order"]), ([], order))

    def test_chosen_numbers_stay_with_the_record(self) -> None:
        records = made(include=[3, 17], exclude=[1], include_scope="each", m=1)
        self.assertTrue(records[0]["rng_version"].endswith("/engine-5"))
        back, errors = parse_upload("r.json", to_json(records).encode("utf-8"))
        self.assertEqual(errors, [])
        self.assertEqual((back[0]["settings"]["include"], back[0]["settings"]["exclude"],
                          back[0]["settings"]["include_scope"]), ([3, 17], [1], "each"))

    def test_full_session_stays_importable(self) -> None:
        records = [record for seed in range(20) for record in
                   made(m=50, mode="auto_relax", h4_disjoint=False, h6_second_disjoint=False,
                        seed=seed)]
        self.assertEqual(len(records), 1000)
        for text, name in ((to_json(records), "a.json"), (to_csv(records), "a.csv")):
            data = text.encode("utf-8-sig")
            self.assertLessEqual(len(data), MAX_BYTES)
            self.assertEqual(len(parse_upload(name, data)[0]), 1000)


if __name__ == "__main__":
    unittest.main()

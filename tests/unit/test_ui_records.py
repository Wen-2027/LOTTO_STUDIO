"""Record export / import. All numbers here are abstract test input, not draws."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.ui.records import (CSV_COLUMNS, MAX_BYTES, from_result,  # noqa: E402
                                     parse_upload, safe_cell, to_csv, to_json)

HEADER = ",".join(CSV_COLUMNS)
GOOD_ROW = "P,1,2,3,4,5,6,7,,,,,"


def sample() -> list[dict]:
    request = {"game": "P", "m": 2, "mode": "strict", "h4_disjoint": True,
               "h6_second_disjoint": True, "seed": 3,
               "previous_draw": {"main": [1, 2, 3, 4, 5, 6]}}
    response = generate(request)
    assert response.tickets
    return from_result(request, response)


class RecordsTest(unittest.TestCase):
    def test_round_trips(self) -> None:
        records = sample()
        loaded, errors = parse_upload("a.json", to_json(records).encode())
        self.assertEqual((loaded, errors), (records, []))
        loaded, errors = parse_upload("a.csv", to_csv(records).encode("utf-8-sig"))
        self.assertEqual(errors, [])
        self.assertEqual(loaded, [{**r, "settings": None} for r in records])
        self.assertEqual(len(json.loads(to_json(records))["settings"]), 1)

    def test_settings_keep_the_relax_order(self) -> None:
        order = ["S03", "S02", "S04", "S05", "S06", "S07", "S08",
                 "S09", "S10", "S11", "S12", "S13", "S14"]
        record = {**sample()[0], "settings": {"m": 2, "relax_order": order}}
        loaded, errors = parse_upload("a.json", to_json([record]).encode())
        self.assertEqual((errors, loaded[0]["settings"]["relax_order"]), ([], order))

    def test_old_settings_are_refused_with_a_reason(self) -> None:
        good = {"game": "P", "main": [1, 2, 3, 4, 5, 6], "second": 1, "settings_ref": 0}
        for old in ({"S05": {"enabled": True, "params": {"tau": 19, "range": [1, 6]}}},
                    {"S06": {"enabled": True, "params": {"h": 10}}}):
            with self.subTest(old=old):
                data = {"format": "lotto_studio_records", "version": 1,
                        "settings": [{"m": 1, "conditions": old}], "records": [good]}
                loaded, errors = parse_upload("a.json", json.dumps(data).encode())
                self.assertEqual(loaded, [])
                self.assertIn("舊版", errors[0])
                self.assertIn("不支援的參數", errors[0])

    def test_full_session_stays_importable(self) -> None:
        records = sample()[:1] * 1000
        for text, name in ((to_json(records), "a.json"), (to_csv(records), "a.csv")):
            data = text.encode("utf-8-sig")
            self.assertLessEqual(len(data), MAX_BYTES)
            self.assertEqual(len(parse_upload(name, data)[0]), 1000)

    def test_bad_rows_are_reported_and_good_rows_kept(self) -> None:
        rows = [GOOD_ROW, "P,1,1,3,4,5,6,7,,,,,", "P,1,2,3,4,5,39,7,,,,,",
                "P,1,2,3,4,5,6,9,,,,,", "L,1,2,3,4,5,6,7,,,,,", "X,1,2,3,4,5,6,,,,,,",
                "P,1,2,3,4,5,6.0,7,,,,,", "P,1,2"]
        loaded, errors = parse_upload("a.csv", "\n".join([HEADER, *rows]).encode())
        self.assertEqual(len(loaded), 1)
        self.assertEqual(len(errors), 7)
        self.assertTrue(errors[0].startswith("第 3 列"))

    def test_formula_injection_is_rejected_and_neutralised(self) -> None:
        for payload in ("=1+1", "+1", "-1", "@SUM(A1)", "\tx"):
            row = f'P,1,2,3,4,5,6,7,,"{payload}",,,'
            loaded, errors = parse_upload("a.csv", f"{HEADER}\n{row}".encode())
            self.assertEqual((loaded, len(errors)), ([], 1), payload)
            self.assertTrue(safe_cell(payload).startswith("'"))
        bad = {"format": "lotto_studio_records", "version": 1, "records": [
            {"game": "P", "main": [1, 2, 3, 4, 5, 6], "second": 1, "rng_version": "=cmd"}]}
        self.assertEqual(parse_upload("a.json", json.dumps(bad).encode())[0], [])

    def test_file_level_limits(self) -> None:
        cases = {
            "big.csv": b"x" * (MAX_BYTES + 1),
            "rows.csv": "\n".join([HEADER, *[GOOD_ROW] * 1001]).encode(),
            "header.csv": b"a,b\n1,2\n",
            "quote.csv": f'{HEADER}\n"P'.encode(),
            "latin.csv": b"\xff\xfe\x00",
            "deep.json": b"[" * 100_000,
            "other.json": b'{"records": []}',
            "a.txt": b"",
        }
        for name, data in cases.items():
            with self.subTest(name=name):
                loaded, errors = parse_upload(name, data)
                self.assertEqual((loaded, len(errors)), ([], 1))

    def test_bad_json_records(self) -> None:
        good = {"game": "P", "main": [1, 2, 3, 4, 5, 6], "second": 1}
        rows = [good, {**good, "note": "x"}, {**good, "second": True}, {**good, "game": ["P"]},
                {**good, "main": None}, {**good, "settings_ref": 0}, 5]
        data = {"format": "lotto_studio_records", "version": 1, "records": rows}
        loaded, errors = parse_upload("a.json", json.dumps(data).encode())
        self.assertEqual((len(loaded), len(errors)), (1, 6))


if __name__ == "__main__":
    unittest.main()

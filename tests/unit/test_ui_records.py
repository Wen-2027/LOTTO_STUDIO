"""Record export / import of really generated candidate tickets (D-089).

T-148 import de-duplication and T-149 clear confirmation are at the end.
No record or file is written by hand; the checks that needed them are preserved, not run,
under the pending register.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from streamlit.testing.v1 import AppTest  # noqa: E402

from lotto_studio.domain import DEFAULT_RELAX_ORDER  # noqa: E402
from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.ui.records import (MAX_BYTES, from_result, not_held,  # noqa: E402
                                     parse_upload, to_csv, to_json)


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


def read(rows: list[dict], name: str) -> list[dict]:
    """What the product reads back from its own export."""
    text = to_json(rows) if name.endswith(".json") else to_csv(rows)
    loaded, errors = parse_upload(name, text.encode("utf-8-sig"))
    assert not errors, errors
    return loaded


def imports(files: list[tuple[str, bytes]]) -> None:
    """A page that imports each file once, in order."""
    import streamlit as st

    from lotto_studio.ui import records_view

    if "done" not in st.session_state:
        st.session_state["done"] = True
        for name, data in files:
            records_view.import_file(name, data)
    records_view.render_import()


class ImportTest(unittest.TestCase):
    def test_the_same_file_again_adds_nothing(self) -> None:
        for name in ("a.json", "a.csv"):
            with self.subTest(name=name):
                loaded = read(made(), name)
                self.assertEqual(not_held([], loaded), loaded)
                self.assertEqual(not_held(loaded, loaded), [])
                self.assertEqual(not_held(made(), loaded), [])  # held since generation
        # the other way round the file has settings the held rows lack: nothing is lost
        richer = read(made(), "a.json")
        self.assertEqual(not_held(read(made(), "a.csv"), richer), richer)
        self.assertEqual(not_held(made(), read(made(seed=4), "a.json")), made(seed=4))

    def test_rows_equal_within_one_file_are_kept(self) -> None:
        twice = made() + made()  # the same request asked twice, both results saved
        self.assertEqual(twice[:2], twice[2:])
        for name in ("a.json", "a.csv"):
            with self.subTest(name=name):
                loaded = read(twice, name)
                self.assertEqual(not_held([], loaded), loaded)
                self.assertEqual(not_held(made(), loaded), loaded[2:])  # one pair is held
                self.assertEqual(not_held(loaded, loaded), [])

    def test_the_page_says_how_many_were_skipped(self) -> None:
        data = to_json(made()).encode()
        app = AppTest.from_function(imports, args=([("a.json", data)] * 2,),
                                    default_timeout=60).run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.session_state["records"]), 2)
        self.assertEqual(app.info[0].value,
                         "上次匯入：成功 0 筆，略過已有的紀錄 2 筆，問題 0 項。")
        self.assertFalse(app.warning)


class ClearTest(unittest.TestCase):
    def test_the_first_press_only_asks_and_cancel_keeps_the_browser_copy(self) -> None:
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180)
        app.session_state["records"] = made()
        app.session_state["persist_loaded"] = True  # the browser had nothing stored
        app.session_state["persist_on"] = True

        def press(label: str) -> None:
            next(b for b in app.button if b.label == label).click()
            app.run()
            self.assertFalse(app.exception)

        def stored() -> int:
            element, = app.get("bidi_component")
            data = json.loads(element.proto.json)
            self.assertEqual(data["op"], "write")
            return len(json.loads(json.loads(data["value"])["records"])["records"])

        def labels() -> set[str]:
            return {b.label for b in app.button} & {"清除本次紀錄", "確定清除", "取消"}

        app.run()
        self.assertEqual((labels(), stored()), ({"清除本次紀錄"}, 2))
        press("清除本次紀錄")
        self.assertEqual(labels(), {"確定清除", "取消"})
        self.assertIn("2 筆", app.warning[-1].value)
        self.assertIn("瀏覽器裡保存的紀錄也會一起清掉", app.warning[-1].value)
        self.assertEqual((len(app.session_state["records"]), stored()), (2, 2))
        press("取消")
        self.assertEqual(labels(), {"清除本次紀錄"})
        self.assertEqual((len(app.session_state["records"]), stored()), (2, 2))
        press("清除本次紀錄")
        press("確定清除")
        self.assertEqual((labels(), app.session_state["records"], stored()), (set(), [], 0))


if __name__ == "__main__":
    unittest.main()

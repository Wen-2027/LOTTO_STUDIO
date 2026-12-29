"""Record export / import of really generated candidate tickets (D-089).

T-148 import de-duplication, T-149 clear confirmation and T-165 export attribution are at the end.
No record or file is written by hand; the checks that needed them are preserved, not run,
under the pending register. Unverified at run time (T-165): the attribution of records made
with draw history or with a previous draw of the daily page, since both need real draw data.
T-175 (the years a record made with history keeps, and an export with no data loaded that names
them) needs real draws too: its wiring is read statically, not run with such a record.
"""
from __future__ import annotations

import ast
import inspect
import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from streamlit.testing.v1 import AppTest  # noqa: E402

from lotto_studio.domain import DEFAULT_RELAX_ORDER  # noqa: E402
from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.ui import local_data, records, records_view  # noqa: E402
from lotto_studio.ui.attribution import STATEMENT, attribution_lines, export_notes  # noqa: E402
from lotto_studio.ui.records import (MAX_BYTES, NOTE_MARK, from_result,  # noqa: E402
                                     not_held, official_use, parse_upload, to_csv, to_json)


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


class CapTest(unittest.TestCase):
    def test_saving_at_the_cap_says_how_many_were_kept(self) -> None:
        """T-204: the records are the engine's own."""
        full = [record for seed in range(20) for record in
                made(m=50, mode="auto_relax", h4_disjoint=False, h6_second_disjoint=False,
                     seed=seed)]
        for held, kept in ((len(full), 0), (len(full) - 2, 2)):
            with self.subTest(held=held):
                app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180)
                app.session_state["records"] = full[:held]
                app.run()

                def button(label: str):
                    return next(b for b in app.button if b.label == label)

                def press(label: str) -> None:
                    button(label).click().run()
                    self.assertFalse(app.exception)

                press("產生號碼")
                count = len(app.session_state["last_result"][1].tickets)
                press("存入我的紀錄")
                self.assertEqual(len(app.session_state["records"]), held + kept)
                self.assertIn(f"已存入 {kept} 筆，{count - kept} 筆未存入",
                              " ".join(w.value for w in app.warning))
                # nothing kept: the result is not taken as saved
                self.assertEqual(button("存入我的紀錄").disabled, kept > 0)
                press("清除本次紀錄")
                press("確定清除")
                self.assertNotIn("未存入", " ".join(w.value for w in app.warning))
                press("存入我的紀錄")
                self.assertEqual(len(app.session_state["records"]), count)
                self.assertIn(f"已存入 {count} 筆。", [s.value for s in app.success])

    def test_the_bought_column_is_only_there_with_bought_records(self) -> None:
        """T-205. The column needs a marked ticket: read statically, unverified at run time."""
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180)
        app.session_state["records"] = made()
        app.run()
        self.assertNotIn("已購期別", app.dataframe[-1].value.columns)
        self.assertIn('**({"已購期別": r.get("draw_period", "")} if bought else {})',
                      inspect.getsource(records_view.render))


class AttributionTest(unittest.TestCase):
    """The attribution lines are the product's own, those for "nothing loaded"."""

    def test_records_made_without_draw_data_carry_none(self) -> None:
        records = made()
        self.assertEqual((official_use(records), export_notes(records)), (([], []), []))
        self.assertNotIn("attribution", json.loads(to_json(records)))
        self.assertNotIn(NOTE_MARK, to_csv(records))

    def test_files_with_attribution_still_import(self) -> None:
        records, notes = made(), attribution_lines(local_data.Health())
        self.assertIn(STATEMENT, notes)
        self.assertIn("未載入資料", notes[0])
        text = to_json(records, notes)
        self.assertEqual(json.loads(text)["attribution"], notes)
        self.assertEqual(parse_upload("a.json", text.encode()), (records, []))
        text = to_csv(records, notes)
        self.assertEqual(text.splitlines()[0], to_csv(records).splitlines()[0])
        self.assertIn(STATEMENT, text)
        plain = [{**r, "settings": None} for r in records]
        # as exported, and as a spreadsheet program saves it: every row padded to one width
        width = text.splitlines()[0].count(",") + 1
        padded = "".join(line + "," * (width - 2) + "\r\n" if line.startswith(NOTE_MARK)
                         else line + "\r\n" for line in text.splitlines())
        for saved in (text, padded):
            self.assertEqual(parse_upload("a.csv", saved.encode("utf-8-sig")), (plain, []))

    def test_records_made_without_history_keep_no_years(self) -> None:
        rows = made()
        self.assertFalse(any("data_years" in row for row in rows))
        self.assertNotIn("data_years", to_json(rows))

    def test_kept_years_are_named_when_no_data_is_loaded(self) -> None:
        """A year as an argument (this one, of the clock): no record and no data."""
        year = date.today().year - 1911
        empty = local_data.Health()
        self.assertIn(f"資料年份（民國）：{year}", attribution_lines(empty, [year])[0])
        self.assertIn("未載入資料，無法列出", attribution_lines(empty)[0])

    def test_the_years_go_from_the_history_to_the_file_and_the_export(self) -> None:
        """Static only: from_result, the two directions of the JSON file, export_notes."""
        def source(function: object) -> str:
            return ast.unparse(ast.parse(inspect.getsource(function)))  # type: ignore[arg-type]

        self.assertIn("_years(request.get('history', ()))", source(records.from_result))
        self.assertIn("{'data_years': years}", source(records.from_result))
        self.assertIn("head['data_years'] = years", source(records.to_json))
        self.assertIn("'data_years': years[index - 1]", source(records._from_json))
        self.assertIn("record['data_years'] = years", source(records._validate))
        self.assertIn("attribution_lines(health if loaded else local_data.Health(), kept)",
                      source(export_notes))

    def test_records_without_years_beside_ones_with_them_are_told(self) -> None:
        """Static only: both kinds of record need real draws."""
        tree = ast.parse(inspect.getsource(export_notes))
        told, = (n for n in ast.walk(tree) if isinstance(n, ast.If)
                 and "另有紀錄沒有記下產生時的資料年份" in ast.unparse(n.body[0]))
        self.assertEqual(ast.unparse(told.test), "kept and (not loaded) and (not all(held))")
        self.assertTrue(ast.unparse(told.body[0]).startswith("out.append("))

    def test_both_pages_hand_the_attribution_to_the_downloads(self) -> None:
        said = attribution_lines(local_data.Health())
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180)
        app.session_state["records"] = made()
        with mock.patch.object(records_view, "export_notes", return_value=said), \
                mock.patch.object(records_view, "to_json", wraps=to_json) as as_json, \
                mock.patch.object(records_view, "to_csv", wraps=to_csv) as as_csv:
            app.run()
        self.assertFalse(app.exception)
        self.assertEqual((as_json.call_args.args[1], as_csv.call_args.args[1]), (said, said))
        from lotto_studio.ui import bought_view
        with mock.patch.object(bought_view, "export_notes", return_value=said), \
                mock.patch.object(bought_view, "to_json", wraps=to_json) as as_json:
            app.segmented_control(key="w_page").set_value("我的購號").run()
        self.assertFalse(app.exception)
        self.assertEqual(as_json.call_args.args[1], said)


if __name__ == "__main__":
    unittest.main()

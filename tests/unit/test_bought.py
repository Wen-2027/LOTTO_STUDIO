"""T-86: bought marks. Inputs are the engine's own tickets and what a user types; no draws."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from streamlit.testing.v1 import AppTest  # noqa: E402

from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.ui import bought, records  # noqa: E402

PERIOD = "115000001"


def saved(game: str = "L") -> list[records.Record]:
    request = {"game": game, "m": 2, "seed": 1}
    return records.from_result(request, generate(request))


def marked(game: str = "L") -> list[records.Record]:
    rows = saved(game)
    rows[0].update(bought=True, draw_period=PERIOD)
    return rows


def reimport(rows: list, **change: object) -> tuple[list, list[str]]:
    data = json.loads(records.to_json(rows))
    data["records"][0].update(change)
    return records.parse_upload("r.json", json.dumps(data).encode("utf-8"))


class RecordTests(unittest.TestCase):
    def test_the_mark_survives_export_and_import(self) -> None:
        for game in ("L", "P"):
            with self.subTest(game=game):
                rows = marked(game)
                again, problems = records.parse_upload("r.json", records.to_json(rows).encode())
                self.assertEqual(problems, [])
                self.assertEqual(again[0]["draw_period"], PERIOD)
                self.assertTrue(again[0]["bought"])
                self.assertNotIn("bought", again[1])

    def test_no_amount_or_half_a_mark_is_accepted(self) -> None:
        for change in ({"amount": 100}, {"bought": False}, {"draw_period": "115000000"},
                       {"draw_period": None}, {"bought": "true"}):
            with self.subTest(change=change):
                again, problems = reimport(marked(), **change)
                self.assertEqual((len(again), len(problems)), (1, 1))

    def test_without_that_period_nothing_is_judged(self) -> None:
        result = bought.check("L", marked(), bought.known_draws((), {}, ()))
        self.assertEqual([(x.index, x.known, x.hits, x.tier) for x in result],
                         [(1, None, None, "")])  # the unmarked ticket is left out
        self.assertEqual(bought.check("P", marked(), {}), [])


class PageTests(unittest.TestCase):
    def test_marking_needs_a_period_and_can_be_undone(self) -> None:
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()
        next(b for b in app.button if b.label == "產生號碼").click().run()
        next(b for b in app.button if b.label == "存入我的紀錄").click().run()
        warning = "請勿放入任何金額"  # told where the file is handed over, on both pages
        self.assertTrue(any(warning in c.value for c in app.caption))
        app.segmented_control(key="w_page").set_value("歷史對獎").run()
        app.multiselect(key="w_bought_pick").set_value([0]).run()

        def press(label: str) -> None:
            next(b for b in app.button if b.label == label).click().run()
            self.assertEqual(len(app.exception), 0)

        press("標記為實際購買")
        self.assertIn("期別", app.error[0].value)
        self.assertNotIn("bought", app.session_state["records"][0])
        app.text_input(key="w_bought_period").set_value(PERIOD).run()
        press("標記為實際購買")
        self.assertEqual(app.session_state["records"][0]["draw_period"], PERIOD)
        self.assertTrue(any("無法核對" in i.value for i in app.info))  # no data source here
        self.assertEqual(len(app.table), 0)
        press("改回僅產生")
        self.assertNotIn("bought", app.session_state["records"][0])


if __name__ == "__main__":
    unittest.main()

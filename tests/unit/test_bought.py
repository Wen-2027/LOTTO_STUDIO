"""T-86: bought marks. Tickets are the engine's own; no period, purchase or draw is made up (D-089).

Run: refusing half a mark or an amount field, leaving unmarked tickets out, and the page up to
where a period is needed. SourceTest is STATIC: it only reads the source, and is not equivalent
to running it. Unverified at run time: a mark surviving export and import, marking and undoing
a real purchase, a marked ticket whose period is missing, and the check against real draws.
"""
from __future__ import annotations

import ast
import dataclasses
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from streamlit.testing.v1 import AppTest  # noqa: E402

from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.ui import (app, batch_view, bought, bought_view, prize,  # noqa: E402
                             prize_view, records)


def saved(game: str = "L") -> list[records.Record]:
    request = {"game": game, "m": 2, "seed": 1}
    return records.from_result(request, generate(request))


def statements(module: object, name: str) -> list[str]:
    """Every statement inside one function of the shipped source."""
    tree = ast.parse(Path(module.__file__).read_text("utf-8"))
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    return [ast.unparse(n) for n in ast.walk(function) if isinstance(n, ast.stmt)]


class RecordTests(unittest.TestCase):
    def test_an_unmarked_ticket_stays_unmarked_over_export_and_import(self) -> None:
        for game in ("L", "P"):
            with self.subTest(game=game):
                rows = saved(game)
                again, problems = records.parse_upload("r.json", records.to_json(rows).encode())
                self.assertEqual((again, problems), (rows, []))
                self.assertNotIn("bought", again[0])

    def test_no_amount_or_half_a_mark_is_accepted(self) -> None:
        """One field of a real export is altered; no period is written."""
        for change, said in (({"amount": None}, "欄位不符"), ({"bought": True}, "購買標記"),
                             ({"bought": False}, "購買標記"), ({"bought": "true"}, "購買標記"),
                             ({"draw_period": ""}, "購買標記")):
            with self.subTest(change=change):
                data = json.loads(records.to_json(saved()))
                data["records"][0].update(change)
                again, problems = records.parse_upload("r.json", json.dumps(data).encode())
                self.assertEqual((len(again), len(problems)), (1, 1))
                self.assertIn(said, problems[0])

    def test_unmarked_tickets_are_left_out(self) -> None:
        self.assertEqual(bought.known_draws((), {}, ()), {})
        for game in ("L", "P"):
            with self.subTest(game=game):
                self.assertEqual(bought.check(game, saved(game), {}), [])


class PageTests(unittest.TestCase):
    def test_marking_needs_a_period_and_can_be_undone(self) -> None:
        """Only the refusal runs, and undo on a ticket that was never marked."""
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()
        next(b for b in app.button if b.label == "產生號碼").click().run()
        next(b for b in app.button if b.label == "存入我的紀錄").click().run()
        warning = "請勿放入任何金額"  # told where the file is handed over, on both pages
        self.assertTrue(any(warning in c.value for c in app.caption))
        app.segmented_control(key="w_page").set_value("我的購號").run()
        app.multiselect(key="w_bought_pick").set_value([0]).run()
        before = [dict(r) for r in app.session_state["records"]]

        def press(label: str) -> None:
            next(b for b in app.button if b.label == label).click().run()
            self.assertEqual(len(app.exception), 0)

        press("標記為實際購買")
        self.assertIn("期別", app.error[0].value)
        self.assertEqual(app.session_state["records"], before)
        press("改回僅產生")
        self.assertEqual(app.session_state["records"], before)

    def test_one_period_is_not_put_on_both_games(self) -> None:
        """T-203: refused before the period is read, so none is typed here."""
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180)
        app.session_state["records"] = saved("L") + saved("P")
        app.run()
        app.segmented_control(key="w_page").set_value("我的購號").run()
        app.multiselect(key="w_bought_pick").set_value([0, 2]).run()
        before = [dict(r) for r in app.session_state["records"]]
        next(b for b in app.button if b.label == "標記為實際購買").click().run()
        self.assertFalse(app.exception)
        self.assertIn("請分開標記", app.error[0].value)
        self.assertEqual(app.session_state["records"], before)


class SourceTest(unittest.TestCase):
    """STATIC checks of code structure; nothing here marks a ticket or names a period."""

    def test_a_mark_is_whole_or_refused_and_is_exported(self) -> None:
        self.assertIn("if bought is not None or period is not None:\n"
                      "    if bought is not True or not isinstance(period, str) "
                      "or (not _PERIOD.fullmatch(period)):\n"
                      "        raise RecordError('購買標記須同時有 bought=true 與 9 位期別')\n"
                      "    record.update(bought=True, draw_period=period)",
                      statements(records, "_validate"))
        # the same form as a typed period, which refuses the sequence 000000
        self.assertEqual(records._PERIOD.pattern, prize._PERIOD.pattern)
        self.assertIn("(?!000000)", records._PERIOD.pattern)
        self.assertLessEqual({"bought", "draw_period"}, records._RECORD_KEYS)
        self.assertNotIn("amount", records._RECORD_KEYS)
        self.assertIn("row = {k: v for k, v in record.items() if k != 'settings'}",
                      statements(records, "to_json"))

    def test_a_period_that_is_not_loaded_is_not_judged(self) -> None:
        code = statements(bought, "check")
        self.assertIn("if record['game'] != game or not record.get('bought'):\n    continue", code)
        self.assertIn("if found is None:\n    out.append(Checked(index, record, None))\n"
                      "    continue", code)
        default = {f.name: f.default for f in dataclasses.fields(bought.Checked)}
        self.assertEqual((default["hits"], default["bonus"], default["tier"]), (None, None, ""))

    def test_marking_takes_a_read_period_and_undoing_drops_both(self) -> None:
        code = statements(bought_view, "_marking")
        self.assertIn("period, problem = read_period(typed)", code)
        self.assertIn("for index in picked:\n"
                      "    if buy:\n"
                      "        rows[index].update(bought=True, draw_period=period)\n"
                      "    else:\n"
                      "        rows[index].pop('bought', None)\n"
                      "        rows[index].pop('draw_period', None)", code)

    def test_a_mark_neither_overwrites_nor_stays_selected(self) -> None:
        """T-203. Both need a marked ticket, so a period: unverified at run time here."""
        code = statements(bought_view, "_marking")
        refusal = next(c for c in code if c.startswith("if buy and (other := sum("))
        self.assertIn("rows[i]['draw_period'] != period", refusal)
        self.assertIn("return", refusal)
        self.assertLess(code.index(refusal),
                        next(i for i, c in enumerate(code) if c.startswith("for index in picked")))
        self.assertIn("st.session_state[_PICK] = []", code)
        self.assertIn("if buy:\n    st.session_state[_MARKED] = "
                      "f'已標記 {len(picked)} 筆（期別 {period}）。'", code)

    def test_bought_tickets_are_listed_without_draws(self) -> None:
        """T-205. The list needs a marked ticket: unverified at run time here."""
        self.assertIn("if game not in shown:\n    _listing(game, rows)",
                      statements(bought_view, "_bought"))
        listing, = (c for c in statements(bought_view, "_listing") if c.startswith("st."))
        self.assertIn("{'筆': index, '期別': record['draw_period'], '號碼': _numbers(record)}",
                      listing)
        self.assertIn("if record['game'] == game and record.get('bought')", listing)

    def test_without_a_data_source_nothing_is_tabled(self) -> None:
        self.assertIn("if data is None or health is None:\n"
                      "    st.info(f'{NOT_ENABLED}（{NO_DATA}）。無法核對。')\n"
                      "    return", statements(bought_view, "_game"))

    def test_earlier_verified_segments_are_looked_up(self) -> None:
        """T-179: a period before a gap needs real draws of two segments."""
        code = statements(bought_view, "_game")
        self.assertIn("data = local_data.current(game, every_segment=True)", code)
        self.assertIn("known = known_draws(chain(*data.earlier, data.draws), health.latest_draw, "
                      "health.daily_draws, health.daily_mismatch)", code)

    def test_the_rule_dates_of_the_judged_periods_are_shown(self) -> None:
        """T-183 (SPEC 4.2). The caption itself needs real draws: unverified at run time."""
        code = statements(bought_view, "_game")
        self.assertIn("used = (prize_table(game, item.known.draw.period) for item in checked "
                      "if item.bonus is not None)", code)
        self.assertIn("if (notes := rule_notes(game, (table.first_period for table in used "
                      "if table is not None))):\n    st.caption(f'獎級規則表：{notes}。')", code)
        self.assertEqual(prize.rule_notes("L", ()), "")

    def test_lotto_results_say_the_extra_prizes_are_not_included(self) -> None:
        """T-192: the notice under a checked 大樂透 table. Needs real draws to appear."""
        tree = ast.parse(Path(bought_view.__file__).read_text("utf-8"))
        body = next(n for n in tree.body
                    if isinstance(n, ast.FunctionDef) and n.name == "_game").body
        top = [ast.unparse(n) for n in body]  # not nested under another condition
        self.assertIn("if game == 'L':\n    st.caption(BONUS_NOTE)", top)
        self.assertEqual(bought_view.BONUS_NOTE, prize.BONUS_NOTE)
        self.assertIn("不含大樂透限期加碼獎項", prize.BONUS_NOTE)

    def test_the_prize_check_below_adds_no_second_attribution_box(self) -> None:
        """T-194: both parts of the page show draws only with real ones."""
        self.assertIn("shown.extend(below())", statements(bought_view, "render"))
        self.assertIn("bought_view.render(below)", statements(app, "_bought_page"))
        self.assertIn("return prize_view.render()", statements(app, "_bought_page"))
        self.assertIn("shown = batch_view.render()", statements(prize_view, "render"))
        self.assertIn("return (game,)", statements(batch_view, "render"))
        for module in (batch_view, prize_view):
            self.assertNotIn("attribution_line(",
                             Path(module.__file__).read_text("utf-8"), module.__name__)

    def test_both_prize_checks_take_the_records_from_one_place(self) -> None:
        """Static (T-263): the batch check needs real draws to get this far."""
        for module, function in ((prize_view, "_results"), (batch_view, "_body")):
            code = statements(module, function)
            self.assertIn("mine, others = records_view.of_game(game)", code, module.__name__)
            self.assertIn("if not mine:\n    return", code, module.__name__)
            self.assertNotIn("目前沒有可對的", Path(module.__file__).read_text("utf-8"))

    def test_shown_draws_are_attributed_once_with_their_notes(self) -> None:
        """T-178: a page that shows draws needs real ones."""
        code = statements(bought_view, "_game")
        self.assertLess(code.index("if not known:\n    return"), code.index("shown.append(game)"))
        self.assertIn("for note in data.notes:\n    st.caption(note)", code)
        self.assertIn("attribution_line(*shown)", statements(bought_view, "render"))


if __name__ == "__main__":
    unittest.main()

"""T-184: last digits and omissions under a result. Tickets are the engine's own candidate
numbers (not draws); no draw is made up (D-089).

Run: the tail figures and the page without any draw data. SourceTests is STATIC: it only reads
the source, and is not equivalent to running it. Unverified at run time: every omission figure,
its table, caption and data warnings, which need real draws.
"""
from __future__ import annotations

import ast
import sys
import unittest
from itertools import combinations
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from streamlit.testing.v1 import AppTest  # noqa: E402

from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.ui import ticket_view  # noqa: E402


class TailTests(unittest.TestCase):
    def test_rows_agree_with_the_printed_numbers(self) -> None:
        for game in ("L", "P"):
            with self.subTest(game=game):
                tickets = generate({"game": game, "m": 5, "seed": 1}).tickets
                ends = [[str(x)[-1] for x in t.main] for t in tickets]
                rows = ticket_view.tail_rows(game, tickets)
                self.assertEqual([r["尾數×個數"] for r in rows],
                                 ["、".join(f"{d}×{e.count(d)}" for d in sorted(set(e)))
                                  for e in ends])
                self.assertEqual([(r["不同尾數"], r["同尾最多"]) for r in rows],
                                 [(str(len(set(e))), str(max(map(e.count, e)))) for e in ends])
                pairs = ticket_view.shared_rows(game, tickets)
                both = [sorted(set(a) & set(b)) for a, b in combinations(ends, 2)]
                self.assertEqual([r["共同尾數種類"] for r in pairs], [str(len(b)) for b in both])
                self.assertEqual([r["共同尾數"] for r in pairs],
                                 ["、".join(b) or "—" for b in both])
                self.assertEqual((pairs[0]["注組"], pairs[-1]["注組"]), ("第 1＋2 注", "第 4＋5 注"))

    def test_no_draws_give_no_omission_figure(self) -> None:
        for game in ("L", "P"):
            tickets = generate({"game": game, "m": 2, "seed": 1}).tickets
            self.assertEqual(ticket_view.gap_rows(game, (), tickets), [])


class PageTests(unittest.TestCase):
    def test_without_data_the_box_is_closed_and_shows_no_omission(self) -> None:
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()
        next(b for b in app.button if b.label == "產生號碼").click().run()
        self.assertEqual(len(app.exception), 0)
        box = next(e for e in app.expander if e.label.startswith("逐注尾數與遺漏"))
        self.assertFalse(box.proto.expanded)
        self.assertTrue(any("不會改變任何一注的中獎機率" in c.value for c in box.caption))
        # composition (a static table: no sideways scroll, T-245) and pairs; no omission table
        self.assertEqual(len(box.dataframe), 1)
        lines = next(m.value for m in box.markdown if m.value.startswith("- 第 1 注：")).split("\n")
        self.assertEqual(len(lines), 5)  # every ticket, none scrolled away
        for line in lines:
            self.assertRegex(line, r"^- 第 \d 注：(\d×\d、?)+（不同尾數 \d、同尾最多 \d）$")
        self.assertTrue(any("不顯示遺漏" in i.value for i in box.info))


class PairTableTests(unittest.TestCase):
    """T-234: what render() asks of st.dataframe. What the grid then draws and prints needs a
    browser and is not checked here."""

    def test_a_long_table_of_pairs_scrolls_and_says_what_print_holds(self) -> None:
        for m, long in ((8, False), (9, True), (50, True)):  # 28, 36 and 1,225 pairs
            with self.subTest(m=m):
                tickets = generate({"game": "L", "m": m, "seed": 1, "h4_disjoint": m <= 8}).tickets
                with mock.patch.object(ticket_view, "st") as page:
                    ticket_view.render("L", tickets)
                (pairs,) = page.dataframe.call_args_list
                composition = next(c.args[0] for c in page.markdown.call_args_list
                                   if c.args[0].startswith("- 第 1 注："))
                self.assertEqual(len(composition.splitlines()), m)  # whole, and it wraps
                self.assertEqual(len(pairs.args[0]), m * (m - 1) // 2)
                self.assertEqual(pairs.kwargs["height"], 360 if long else "content")
                said = [c.args[0] for c in page.caption.call_args_list if "列印" in c.args[0]]
                self.assertEqual(said, [f"共 {m * (m - 1) // 2:,} 組，在表內捲動查看；"
                                        "列印只含表中當時看得到的列。"] if long else [])


class SourceTests(unittest.TestCase):
    """STATIC checks of code structure; no draw is loaded or made up."""

    def test_omissions_come_from_the_loaded_draws_only(self) -> None:
        tree = ast.parse(Path(ticket_view.__file__).read_text("utf-8"))
        function = next(n for n in tree.body
                        if isinstance(n, ast.FunctionDef) and n.name == "_omissions")
        code = [ast.unparse(n) for n in function.body]
        self.assertEqual(code[0], "data = local_data.current(game)")
        self.assertEqual(code[2], "rows = gap_rows(game, () if data is None else data.draws, tickets)")
        self.assertTrue(code[3].startswith("if data is None or not rows:\n"))
        self.assertTrue(code[3].endswith("\n    return"))
        self.assertEqual(code[-1], "data_warnings(data, game, data.last_date)")


if __name__ == "__main__":
    unittest.main()

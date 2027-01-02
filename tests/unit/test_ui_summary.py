"""The copyable update summary of the health page (L-A00 8303189461), without any draw.

Only states that need no made-up record (D-089): nothing loaded, a file that cannot be
loaded, plain formatting, and what the source code may read. The figures of a loaded data
set are not exercised here.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path
from unittest import mock

import test_ui_local_data as fixtures
from test_bought import statements
from test_ui_health import PageBase
from lotto_studio import version
from lotto_studio.ui import health_view, local_data

VIEW = Path(health_view.__file__)
# what the summary may read of a report; no numbers drawn, data hash, address or error text
ALLOWED = {
    "problem", "packed_at", "packed_by", "unconfirmed", "run_missing", "attempt", "attempt_at",
    "run_problems", "daily_halted", "daily_draws", "daily_included", "yearly_draw", "daily_mismatch",
    "daily_skipped", "missing", "latest_draw", "rows", "overdue", "status",
    "quarantined_periods", "integrity_errors", "dataset_72921",
}


class SummaryTextTest(unittest.TestCase):
    def test_nothing_loaded_is_nv_and_the_reason_is_left_out(self) -> None:
        reports = {g: local_data.Health(problem=f"原因-{g}-不得帶出") for g in ("L", "P")}
        text = health_view.update_summary(reports, "")
        self.assertIn("程式版本：NV", text)
        self.assertIn("兩彩種都未載入：更新與同步狀態 NV", text)
        self.assertEqual(text.count("未載入（NV）"), 2)
        self.assertNotIn("不得帶出", text)

    def test_one_unloaded_game_keeps_the_other_and_no_overdue_proves_no_schedule(self) -> None:
        reports = {"L": local_data.Health(), "P": local_data.Health(problem="x")}
        with mock.patch.object(local_data, "remote", return_value=False):
            text = health_view.update_summary(reports, version.line())
        self.assertIn("同步逾期：未發現；只看已載入彩種（不代表排程已執行，也不代表已取得新期）", text)
        self.assertIn("排程實際執行證據：NV", text)
        self.assertNotIn("成功", text)
        self.assertIn("年度檔最近嘗試：NV｜NV（尚無紀錄）", text)
        self.assertIn("[大樂透]\n年度檔最新期別：NV（NV）\n年度檔正式期數：0\n每日待核：0 筆\n", text)
        self.assertNotIn("最新可計算期別", text)
        self.assertIn("[威力彩]\n未載入（NV）", text)

    def test_only_the_expected_format_gets_through(self) -> None:
        for value in ("", "C:\\private", "https://example.invalid", "1234567890", None):
            with self.subTest(value=value):
                self.assertEqual(health_view._only(health_view.PERIOD, value), "NV")
        self.assertEqual(health_view._when(""), "NV")
        self.assertEqual(health_view._when("not a time"), "NV")
        self.assertEqual(health_view._some([]), "")
        letters = [f"x{n}" for n in range(12)]
        self.assertEqual(health_view._some(letters),
                         f"（{'、'.join(letters[2:])}；只列最後 10 筆）")

    def test_it_reads_only_the_named_fields_and_loads_nothing(self) -> None:
        tree = ast.parse(VIEW.read_text("utf-8"))
        parts = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)
                 and node.name in ("update_summary", "_game_summary", "_period_day",
                                   "_yearly_rows", "_usable_rows")}
        self.assertEqual(len(parts), 5)
        nodes = [node for part in parts.values() for node in ast.walk(part)]
        read = {n.attr for n in nodes if isinstance(n, ast.Attribute)
                and isinstance(n.value, ast.Name) and n.value.id in ("health", "one", "h")}
        self.assertLessEqual(read, ALLOWED)
        keys = {n.args[0].value for n in nodes
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and n.func.attr == "get" and n.args and isinstance(n.args[0], ast.Constant)}
        self.assertEqual(keys, {"period", "date"})  # of a draw: never "main" or "extra"
        called = {n.attr for n in nodes if isinstance(n, ast.Attribute)
                  and isinstance(n.value, ast.Name) and n.value.id == "local_data"}
        self.assertLessEqual(called, {"Health", "remote"})


class OneDefinitionTest(unittest.TestCase):
    """T-31. STATIC: the figures of a loaded data set need real draws (D-089), unverified."""

    def test_overview_detail_and_summary_share_the_yearly_and_usable_figures(self) -> None:
        overview = "\n".join(statements(health_view, "_draw_rows"))
        for said in ("YEARLY_ROWS: _yearly_rows", "'可計算期數': _usable_rows",
                     "USABLE_LATEST: lambda h: _plain(h.latest_draw",
                     "YEARLY_LATEST: lambda h: _plain(h.yearly_draw"):
            self.assertIn(said, overview)
        self.assertIn("'年度檔最新開獎日期': lambda h: _plain(h.yearly_draw", overview)
        self.assertIn("含每日待核", "\n".join(statements(health_view, "_usable_rows")))
        self.assertIn("'（最新可計算期，屬每日待核）' if h.daily_included else ''", overview)
        normal = "\n".join(statements(health_view, "_normal_text"))
        self.assertIn("if any((h.daily_draws for h in good.values())) else", normal)
        detail = "\n".join(statements(health_view, "_summary"))
        self.assertIn("('未隔離期別數', _usable_rows(health))", detail)
        self.assertIn("(YEARLY_ROWS, _yearly_rows(health))", detail)
        summary = "\n".join(statements(health_view, "_game_summary"))
        for said in ("_yearly_rows(health)", "_usable_rows(health)", "{YEARLY_LATEST}",
                     "{YEARLY_ROWS}", "{USABLE_LATEST}"):
            self.assertIn(said, summary)
        # the formulas are written in one place only
        source = VIEW.read_text("utf-8")
        self.assertEqual(source.count("health.rows - health.daily_included"), 1)
        self.assertNotRegex(source, r"\bh\.rows\b")
        self.assertNotIn("是否入庫以最新期別為準", source)

    def test_the_latest_draw_is_looked_up_again_only_if_daily_draws_were_left_out(self) -> None:
        """STATIC: yearly is a filter of the clean rows, so equal length means equal rows."""
        source = statements(local_data, "_read_health")[0]  # the whole function
        self.assertEqual(source.count("_latest("), 2)
        for said in ("yearly = resolved.clean\n", "yearly = yearly[~yearly['period'].isin(",
                     "included = len(resolved.clean) - len(yearly)",
                     "latest = _latest(observations, resolved.clean)",
                     "(_latest(observations, yearly) if included else latest)"):
            self.assertIn(said, source)


class SummaryPageTest(PageBase):
    def test_shown_once_from_the_reports_the_page_already_has(self) -> None:
        fixtures.write(self.root, fixtures.HEADER_ONLY)
        with mock.patch.object(local_data, "current_health",
                               wraps=local_data.current_health) as loaded, \
                mock.patch.object(version, "line", wraps=version.line) as lines:
            app = self.open("資料健康", True, "localhost")
            self.assertEqual(len(app.exception), 0)
            loaded.reset_mock()
            lines.reset_mock()
            app.run()
        self.assertEqual((loaded.call_count, lines.call_count), (2, 1))  # one per game, once
        blocks = [block.value for block in app.code if "更新摘要" in block.value]
        self.assertEqual(len(blocks), 1)
        self.assertIn("兩彩種都未載入", blocks[0])
        self.assertIn(version.line(), blocks[0])
        self.assertNotIn(str(self.root), blocks[0])

    def test_the_button_script_only_writes_the_clipboard(self) -> None:
        script = VIEW.with_name("copy_button.js").read_text("utf-8")
        self.assertEqual(script.count("navigator."), 2)  # the comment and the one write
        self.assertIn("navigator.clipboard.writeText(data.text)", script)
        for word in ("fetch", "XMLHttpRequest", "WebSocket", "sendBeacon", "Storage", "cookie",
                     "setStateValue", "setTriggerValue", "innerHTML", "http://", "https://"):
            self.assertNotIn(word, script.replace("outside https and localhost", ""))


if __name__ == "__main__":
    unittest.main()

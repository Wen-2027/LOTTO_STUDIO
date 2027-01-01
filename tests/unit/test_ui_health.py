"""Data health page (T-55): what it shows without any draw (D-086).

Files exist only in temporary directories.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path
from unittest import mock

import test_ui_local_data as fixtures
from test_bought import statements
from test_ui_stats_page import PageBase
from lotto_studio.ui import health_view, local_data, panel
from lotto_studio.ui.texts import NOT_ENABLED, older_segments_notice


class HealthLoaderTest(fixtures.Base):
    def test_problems_carry_nothing_else(self) -> None:
        for content, reason in ((fixtures.HEADER_ONLY, "沒有任何期別"),):
            with self.subTest(reason=reason):
                fixtures.write(self.root, content)
                health = local_data.load_health(str(self.root), "L")
                self.assertIn(reason, health.problem)
                self.assertEqual(health, local_data.Health(problem=health.problem))
                self.assertNotIn(str(self.root), health.problem)


class StatusWordTest(unittest.TestCase):
    """T-124: every status is shown in Chinese; only the SPEC 8.2 mark keeps its code."""

    def test_every_status_has_a_chinese_label(self) -> None:
        labels = health_view.STATUS_LABEL
        self.assertEqual(set(labels), set(health_view.STATUS_TEXT))
        for code, label in labels.items():
            self.assertEqual(code in label, code == "GAP_UNVERIFIED", label)


class DailyListingTest(unittest.TestCase):
    """T-233. Static only: the table itself needs real daily draws (D-089), unverified."""

    def test_every_waiting_daily_draw_is_listed(self) -> None:
        listing, = (c for c in statements(health_view, "_waiting") if c.startswith("st.table("))
        self.assertIn("for d in health.daily_draws]", listing)  # all of them, not daily_draw
        self.assertIn("_waiting(health)", statements(health_view, "render"))
        rows = "\n".join(statements(health_view, "_draw_rows"))
        self.assertIn("len(h.daily_draws)", rows)
        self.assertIn("rows = _draw_rows(good)", statements(health_view, "_overview"))


class OlderSegmentsTest(unittest.TestCase):
    """T-291. The wording is run on counts; where the selection page says it is static only:
    the page with several segments needs real draws (D-089), unverified."""

    def test_it_says_how_many_are_used_and_left_out(self) -> None:
        said = older_segments_notice(5, (2_000, 191))
        self.assertIn("最新一段連續區段的 5 期", said)
        self.assertIn("較早的 2 段共 2,191 期未納入", said)

    def test_the_selection_page_says_it_outside_the_fold(self) -> None:
        tree = ast.parse(Path(panel.__file__).read_text("utf-8"))
        function, = (n for n in tree.body
                     if isinstance(n, ast.FunctionDef) and n.name == "_data_status")
        # a statement of the function itself, so not inside the expander
        notice, = (s for s in map(ast.unparse, function.body) if "older_segments_notice(" in s)
        self.assertTrue(notice.startswith(
            "if health is not None and len(health.segments) > 1:\n    st.warning("), notice)
        self.assertIn("older_segments_notice(len(data.history), "
                      "[s['rows'] for s in health.segments[:-1]])", notice)


class HealthPageTest(PageBase):
    def test_no_figures_without_usable_data(self) -> None:
        fixtures.write(self.root, fixtures.HEADER_ONLY)
        for configured, address in ((False, "localhost"), (True, "localhost"), (True, "0.0.0.0")):
            with self.subTest(configured=configured, address=address), \
                    mock.patch.object(local_data, "_guarded",
                                      wraps=local_data._guarded) as read:
                app = self.open("資料健康", configured, address)
                self.assertEqual((len(app.table), len(app.success)), (0, 0))  # never "normal"
                self.assertTrue(any(i.value.startswith(NOT_ENABLED) for i in app.info))
                if not configured or address == "0.0.0.0":
                    read.assert_not_called()


if __name__ == "__main__":
    unittest.main()

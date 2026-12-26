"""Statistics page with a local data directory (T-46).

The only file is the header without rows of test_ui_local_data (the empty state); files exist only in temporary directories.
"""
from __future__ import annotations

import os
import unittest
from unittest import mock

from streamlit.testing.v1 import AppTest

import test_ui_local_data as fixtures
from lotto_studio.ui import local_data
from lotto_studio.ui.texts import NOT_ENABLED


class PageBase(fixtures.Base):
    def open(self, page: str, configured: bool = True, address: str = "localhost") -> AppTest:
        fixtures.set_server_address(self, address)
        patch = mock.patch.dict(os.environ, {local_data.ENV_VAR: str(self.root)}
                                if configured else {})
        patch.start()
        self.addCleanup(patch.stop)
        app = AppTest.from_file(str(fixtures.ROOT / "streamlit_app.py"),
                                default_timeout=180).run()
        app.segmented_control(key="w_page").set_value(page).run()
        self.assert_clean(app)
        return app

    def assert_clean(self, app: AppTest) -> None:
        self.assertEqual([e.value for e in app.exception], [])


class StatisticsPageTest(PageBase):
    def test_no_figures_without_usable_data(self) -> None:
        fixtures.write(self.root, fixtures.HEADER_ONLY)
        for configured, address in ((False, "localhost"), (True, "localhost"), (True, "0.0.0.0")):
            with self.subTest(configured=configured, address=address):
                app = self.open("歷史統計", configured, address)
                self.assertEqual(len(app.table), 0)
                self.assertTrue(any(i.value.startswith(NOT_ENABLED) for i in app.info))


if __name__ == "__main__":
    unittest.main()

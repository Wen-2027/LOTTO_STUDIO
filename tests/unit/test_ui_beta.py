"""The status notice, the busy notice, and no draw-data access from the app."""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.domain import Response, Status  # noqa: E402
from lotto_studio.engine import api, count_passes, generate  # noqa: E402
from lotto_studio.ui.messages import counting_time_limited, time_limited  # noqa: E402
from lotto_studio.ui.texts import (BUSY_NOTE, FOOTER, LOCAL_DATA_NOTICE, NO_DATA_NOTICE,  # noqa: E402
                                   NOT_ENABLED, REMOTE_DATA_NOTICE)

# runs in a fresh interpreter: any connection attempt or data module fails the check
OFFLINE_SCRIPT = """
import socket, sys
from streamlit.testing.v1 import AppTest
attempts = []
def refuse(self, address):
    attempts.append(address)
    raise OSError("network disabled in this test")
socket.socket.connect = socket.socket.connect_ex = refuse
app = AppTest.from_file(sys.argv[1], default_timeout=180).run()
app.radio(key="w_game").set_value("P").run()
for label in ("產生號碼", "計算通過比例"):
    next(b for b in app.button if b.label == label).click()
    app.run()
for page in ("歷史統計", "策略回測", "歷史對獎", "資料健康"):
    app.segmented_control(key="w_page").set_value(page).run()
    assert not app.exception, page
assert not attempts, attempts
loaded = [m for m in sys.modules if m.startswith("lotto_studio.data")]
assert not loaded, loaded
assert "lotto_studio.engine" in sys.modules
"""


def start() -> AppTest:
    return AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()


def press(app: AppTest, label: str) -> None:
    next(b for b in app.button if b.label == label).click()
    app.run()


def shown(app: AppTest) -> list[str]:
    return [i.value for i in app.info]


class StatusNoticeTest(unittest.TestCase):
    def test_notice_and_statement_come_before_the_controls(self) -> None:
        app = start()
        self.assertEqual([c.value for c in app.caption][0], FOOTER)
        self.assertEqual(shown(app)[0], NO_DATA_NOTICE)
        for page in ("歷史統計", "策略回測", "歷史對獎", "資料健康"):
            app.segmented_control(key="w_page").set_value(page).run()
            self.assertEqual(shown(app)[0], NO_DATA_NOTICE, page)

    def test_each_notice_states_its_setting_and_claims_no_release(self) -> None:
        for notice, state in ((NO_DATA_NOTICE, "未設定開獎資料來源"),
                              (LOCAL_DATA_NOTICE, "已指定本機資料目錄"),
                              (REMOTE_DATA_NOTICE, "已設定遠端資料，僅限擁有者")):
            with self.subTest(state=state):
                self.assertTrue(notice.startswith(f"**{state}**"))
                for word in ("Beta", "測試版", "正式", "驗收"):
                    self.assertNotIn(word, notice)

    def test_history_conditions_are_marked_even_when_disabled(self) -> None:
        app = start()
        marked = [c.value for c in app.caption if NOT_ENABLED in c.value]
        self.assertEqual(len(marked), 4)  # S06, S07, S13 and the summary line
        for cid in ("S06", "S07", "S13"):
            app.toggle(key=f"w_L_{cid}_enabled").set_value(False).run()
        self.assertEqual(len([c for c in app.caption if NOT_ENABLED in c.value]), 3)

    def test_statistics_inputs_are_disabled_without_data(self) -> None:
        app = start()
        app.segmented_control(key="w_page").set_value("歷史統計").run()
        self.assertTrue(app.number_input(key="w_x_L_hot_n").disabled)
        self.assertTrue(app.selectbox(key="w_x_P_Wsel").disabled)
        self.assertEqual(sum(NOT_ENABLED in x for x in shown(app)[1:]), 3)


class BusyNoticeTest(unittest.TestCase):
    def test_busy_engine_shows_the_notice(self) -> None:
        def short_wait(request):
            return generate({**request, "time_limit_ms": 100})

        with mock.patch("lotto_studio.ui.selection.generate", short_wait), api._MEMORY_LOCK:
            app = start()
            press(app, "產生號碼")
        self.assertIn("UNKNOWN", app.error[0].value)
        self.assertIn(BUSY_NOTE, shown(app))

    def test_count_busy_shows_the_notice(self) -> None:
        def short_wait(payload):
            return count_passes({**payload, "time_limit_ms": 100})

        with mock.patch("lotto_studio.ui.pass_ratio.count_passes", short_wait), api._COUNT_LOCK:
            app = start()
            press(app, "計算通過比例")
        self.assertIn(BUSY_NOTE, shown(app))

    def test_normal_result_has_no_notice(self) -> None:
        app = start()
        app.radio(key="w_game").set_value("P").run()
        press(app, "產生號碼")
        self.assertNotIn(BUSY_NOTE, shown(app))

    def test_only_time_causes_count(self) -> None:
        def response(status: Status, limit: str | None, reason: str | None = None) -> Response:
            out = Response(status, shortfall_reason=reason)
            out.diagnostics.limit_hit = limit
            return out

        partial = "stopped by {}; returned 1 of 2 tickets; not proven maximum"
        self.assertTrue(time_limited(response(Status.UNKNOWN, "time_limit_ms")))
        self.assertTrue(time_limited(
            response(Status.PARTIAL, "time_limit_ms", partial.format("time_limit_ms"))))
        for case in (
                response(Status.UNKNOWN, "node_limit"),
                response(Status.UNKNOWN, None),
                response(Status.PARTIAL, "node_limit", partial.format("node_limit")),
                response(Status.PARTIAL, None, "x; returned 1 of 2 tickets; proven maximum"),
                response(Status.PARTIAL, "time_limit_ms",
                         "x; returned 1 of 2 tickets; proven maximum"),
                response(Status.FEASIBLE, "time_limit_ms"),
                response(Status.INFEASIBLE, None)):
            with self.subTest(case=case):
                self.assertFalse(time_limited(case))
        self.assertTrue(counting_time_limited(["another count is running"]))
        self.assertTrue(counting_time_limited(["stopped by time_limit_ms"]))
        self.assertFalse(counting_time_limited(["out of memory"]))


class OfflineTest(unittest.TestCase):
    def test_app_never_connects_or_loads_the_data_layer(self) -> None:
        result = subprocess.run(
            [sys.executable, "-B", "-c", OFFLINE_SCRIPT, str(ROOT / "streamlit_app.py")],
            capture_output=True, text=True, timeout=600)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()

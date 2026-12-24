"""Pass ratios in the condition panel: on demand, never stale, no numbers on failure."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.domain.models import PassCounts, Status  # noqa: E402
from lotto_studio.engine import count_passes  # noqa: E402
from lotto_studio.ui.pass_ratio import format_ratio  # noqa: E402

TARGET = "lotto_studio.ui.pass_ratio.count_passes"
BUTTON = "計算通過比例"


def start() -> AppTest:
    app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()
    app.radio(key="w_game").set_value("P").run()  # the smaller pool keeps the test quick
    return app


def press(app: AppTest) -> AppTest:
    next(b for b in app.button if b.label == BUTTON).click()
    return app.run()


class FormatTest(unittest.TestCase):
    def test_partial_shares_never_read_as_all_or_nothing(self) -> None:
        total = 10_000_000
        self.assertEqual(format_ratio(0, total), "0%")
        self.assertEqual(format_ratio(total, total), "100%")
        self.assertEqual(format_ratio(1, total), "< 0.01%")
        self.assertEqual(format_ratio(total - 1, total), "> 99.99%")
        self.assertEqual(format_ratio(total // 4, total), "25.00%")


class PassRatioAppTest(unittest.TestCase):
    def test_computed_only_on_request_and_dropped_when_settings_change(self) -> None:
        with mock.patch(TARGET, wraps=count_passes) as counting:
            app = start()
            self.assertEqual((counting.call_count, len(app.table)), (0, 0))
            press(app)
            self.assertEqual([e.value for e in app.exception], [])
            self.assertEqual(counting.call_count, 1)
            expected = count_passes(counting.call_args.args[0])
            shown, suspended = app.table[0].value, app.table[1].value
            self.assertEqual([x.split()[0] for x in shown["條件"]],
                             [*expected.pass_count_by_condition, "全部同時通過"])
            self.assertEqual(shown["通過組合數"].iloc[-1], f"{expected.joint_count:,}")
            # no data: listed as suspended, never counted
            self.assertEqual([x.split()[0] for x in suspended["條件"]],
                             ["S06", "S07", "S13", "S14"])
            # settings that play no part in counting keep the result
            app.number_input(key="w_m").set_value(3).run()
            self.assertEqual(len(app.table), 2)
            app.toggle(key="w_P_S04_enabled").set_value(False).run()
            self.assertEqual((counting.call_count, len(app.table)), (1, 0))
            # back to the counted settings: served from the session cache
            app.toggle(key="w_P_S04_enabled").set_value(True).run()
            press(app)
            self.assertEqual((counting.call_count, len(app.table)), (1, 2))
            sent = counting.call_args.args[0]
            self.assertEqual(set(sent), {"game", "m", "conditions", "previous_draw"})

    def test_failures_are_explained_without_numbers_and_can_be_retried(self) -> None:
        cases = (
            (Status.UNKNOWN, "another count is running", "正在計算另一份通過比例"),
            (Status.UNKNOWN, "stopped by time_limit_ms", "達到時間上限"),
            (Status.UNKNOWN, "out of memory", "記憶體不足"),
        )
        for status, message, expected in cases:
            with self.subTest(message=message), \
                    mock.patch(TARGET, return_value=PassCounts(status, messages=[message])) as counting:
                app = press(start())
                self.assertEqual([e.value for e in app.exception], [])
                self.assertEqual(len(app.table), 0)
                self.assertIn(expected, app.error[0].value)
                self.assertNotIn(message, app.error[0].value)
                press(app)
                self.assertEqual(counting.call_count, 2)

    def test_locked_condition_without_data_gives_no_numbers(self) -> None:
        app = start()
        app.checkbox(key="w_P_S14_locked").set_value(True).run()
        press(app)
        self.assertEqual(len(app.table), 0)
        self.assertIn("DATA_UNAVAILABLE", app.error[0].value)
        self.assertIn("需要上一期號碼", app.error[0].value)


if __name__ == "__main__":
    unittest.main()

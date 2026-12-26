"""Local private data loading (T-45): the states without any draw.

No draw record is built (D-086): a file here is a header without rows, or unreadable.
Files exist only in temporary directories.
"""
from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streamlit import config as st_config
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.data import draws  # noqa: E402
from lotto_studio.ui import local_data  # noqa: E402
from lotto_studio.ui.messages import translate  # noqa: E402
from lotto_studio.ui.texts import NO_DATA_NOTICE  # noqa: E402

os.environ.pop(local_data.ENV_VAR, None)  # the other UI tests assume an unconfigured app

HEADER_ONLY = (",".join(draws.CANONICAL) + "\n").encode()  # a data file without any period
EMPTY = "資料檔沒有任何期別。"


def junk_row() -> bytes:
    """A line of letters whose row hash cannot match; its number cells stay empty."""
    cells = ("" if c in (*draws.MAIN, "extra") else "x" for c in draws.CANONICAL)
    return (",".join(cells) + "\n").encode()


def write(root: Path, content: bytes, game: str = "L") -> Path:
    path = root / "observations" / f"draws_{game}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def snapshot(root: Path) -> dict[str, tuple[str, int]]:
    return {p.relative_to(root).as_posix():
            (hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "", p.stat().st_mtime_ns)
            for p in root.rglob("*")}


def set_server_address(case: unittest.TestCase, value: str | None) -> None:
    case.addCleanup(st_config.set_option, "server.address",
                    st_config.get_option("server.address"))
    st_config.set_option("server.address", value)


class Base(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def load(self, game: str = "L") -> local_data.LocalData:
        return local_data.load(str(self.root), game)

    def assert_unusable(self, data: local_data.LocalData, reason: str) -> None:
        self.assertIn(reason, data.problem)
        self.assertEqual((data.history, data.last_date), ((), ""))
        self.assertNotIn(str(self.root), data.problem)


class LoaderTest(Base):
    def test_unset_variable_looks_nowhere(self) -> None:
        for value in (None, "", "   "):
            with self.subTest(value=value), mock.patch.dict(os.environ), \
                    mock.patch.object(local_data, "load") as load:
                os.environ.pop(local_data.ENV_VAR, None)
                if value is not None:
                    os.environ[local_data.ENV_VAR] = value
                self.assertIsNone(local_data.current("L"))
                load.assert_not_called()

    def test_only_a_loopback_server_reads_the_data(self) -> None:
        write(self.root, HEADER_ONLY)
        with mock.patch.dict(os.environ, {local_data.ENV_VAR: str(self.root)}):
            for address in (None, "", "0.0.0.0", "::", "192.0.2.1"):
                with self.subTest(address=address), \
                        mock.patch.object(local_data, "load") as load:
                    set_server_address(self, address)
                    data = local_data.current("L")
                    self.assertEqual((data.problem, data.history),
                                     (local_data.NOT_LOOPBACK, ()))
                    load.assert_not_called()
            for address in local_data.LOOPBACK:
                with self.subTest(address=address):
                    set_server_address(self, address)
                    self.assertEqual(local_data.current("L").problem, EMPTY)  # it was read

    def test_missing_directory_and_file(self) -> None:
        self.assert_unusable(local_data.load(str(self.root / "absent"), "L"), "找不到")
        self.assert_unusable(self.load(), "缺少 observations/draws_L.csv")
        write(self.root, HEADER_ONLY)
        self.assert_unusable(self.load("P"), "缺少 observations/draws_P.csv")

    def test_damaged_and_empty_files(self) -> None:
        set_server_address(self, "localhost")
        for reason, content in (("沒有任何期別", HEADER_ONLY), ("雜湊不符", HEADER_ONLY + junk_row()),
                                ("檔案格式不符", b"a,b\n1,2\n"), ("壞檔", b"\xff\xfe\x00 not text"),
                                ("壞檔", b"")):
            with self.subTest(reason=reason, content=content[-60:]):
                write(self.root, content)
                before = snapshot(self.root)
                self.assert_unusable(self.load(), reason)
                self.assertEqual(snapshot(self.root), before)  # nothing is written

    def test_read_errors_do_not_escape(self) -> None:
        write(self.root, HEADER_ONLY)
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("denied")):
            self.assert_unusable(self.load(), "無法讀取")

    def test_short_history_message_does_not_claim_there_is_no_data(self) -> None:
        self.assertIn("尚無", translate("S07: needs 50 periods of history, got 0"))
        self.assertNotIn("尚無", translate("S07: needs 50 periods of history, got 5"))


class AppTestWithLocalData(Base):
    def start(self, directory: Path, address: str | None = "localhost") -> AppTest:
        set_server_address(self, address)
        patch = mock.patch.dict(os.environ, {local_data.ENV_VAR: str(directory)})
        patch.start()
        self.addCleanup(patch.stop)
        return AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()

    def press(self, app: AppTest, label: str) -> None:
        next(b for b in app.button if b.label == label).click()
        app.run()
        self.assertEqual([e.value for e in app.exception], [])

    def test_bad_data_is_a_warning_not_an_error(self) -> None:
        write(self.root, b"broken")
        app = self.start(self.root)
        self.assertEqual([e.value for e in app.exception], [])
        self.assertTrue(any("本機資料未載入：壞檔" in w.value for w in app.warning))
        self.press(app, "產生號碼")
        self.assertNotIn("history", app.session_state["last_result"][0])
        self.assertIn("S06", [s.condition for s in app.session_state["last_result"][1].suspended])

    def test_server_open_to_other_machines_loads_nothing(self) -> None:
        write(self.root, HEADER_ONLY)
        for address in (None, "0.0.0.0"):
            with self.subTest(address=address):
                app = self.start(self.root, address)
                self.assertEqual([e.value for e in app.exception], [])
                self.assertTrue(any("--server.address localhost" in w.value
                                    for w in app.warning))
                self.assertFalse(any("連續區段" in i.value for i in app.info))
                self.press(app, "產生號碼")
                self.assertNotIn("history", app.session_state["last_result"][0])

    def test_unset_variable_keeps_the_public_app_unchanged(self) -> None:
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()
        self.assertEqual(app.info[0].value, NO_DATA_NOTICE)
        self.assertFalse(any("本機資料" in x.value for x in [*app.info, *app.warning]))
        self.press(app, "產生號碼")
        self.assertNotIn("history", app.session_state["last_result"][0])


if __name__ == "__main__":
    unittest.main()

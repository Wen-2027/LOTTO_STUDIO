"""Local private data loading (T-45).

Every input here is an ABSTRACT TEST VALUE: period years 999/998, one made-up source
id, calendar days counted from 2001-01-01 and numbers produced by a formula. None of
it is a draw record; files exist only in temporary directories.
"""
from __future__ import annotations

import hashlib
import io
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import pandas as pd
from streamlit import config as st_config
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.data import draws, quality  # noqa: E402
from lotto_studio.engine import count_passes, generate  # noqa: E402
from lotto_studio.ui import local_data  # noqa: E402
from lotto_studio.ui.messages import translate  # noqa: E402
from lotto_studio.ui.records import from_result, to_csv, to_json  # noqa: E402
from lotto_studio.ui.texts import LOCAL_DATA_NOTICE, NO_DATA_NOTICE, NOT_ENABLED  # noqa: E402

os.environ.pop(local_data.ENV_VAR, None)  # the other UI tests assume an unconfigured app

SOURCE = {"abstract-test": quality.Source(
    origin="abstract-test", official=True, analysis_confirmed=True,
    rights_fully_verified=True)}
COLUMNS = ("period", "draw_date", *draws.MAIN, "extra")
START = date(2001, 1, 1)


def abstract_frame(seqs: list[int], game: str = "L", year: int = 999,
                   start: date = START, source: str = "abstract-test") -> pd.DataFrame:
    """Rows in the canonical schema; seq decides period, date and numbers."""
    pool = draws.GAMES[game].pool
    rows = []
    for seq in seqs:
        numbers = [(seq + 6 * k) % pool + 1 for k in range(6)]
        extra = (seq + 36) % pool + 1 if game == "L" else seq % 8 + 1
        rows.append((f"{year}{seq:06d}", (start + timedelta(days=seq)).isoformat(),
                     *map(str, numbers), str(extra)))
    table = pd.DataFrame(rows, columns=list(COLUMNS), dtype="string")
    return draws.normalise(table, game, {c: c for c in COLUMNS}, "%Y-%m-%d",
                           source, "2001-01-01T00:00:00Z")


def write(root: Path, content: pd.DataFrame | bytes, game: str = "L") -> Path:
    path = root / "observations" / f"draws_{game}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, pd.DataFrame):
        content = content.to_csv(index=False).encode()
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
        patch = mock.patch.dict(quality.SOURCES, SOURCE)
        patch.start()
        self.addCleanup(patch.stop)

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
        write(self.root, abstract_frame([1, 2]))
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
                    self.assertEqual(len(local_data.current("L").history), 2)

    def test_latest_segment_only_and_nothing_written(self) -> None:
        # 4 and 5 are missing: the earlier run 1..3 must not be joined to 6..10
        write(self.root, abstract_frame([1, 2, 3, 6, 7, 8, 9, 10]))
        set_server_address(self, "localhost")
        before = snapshot(self.root)
        with mock.patch.dict(os.environ, {local_data.ENV_VAR: str(self.root)}):
            data = local_data.current("L")
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(data.problem, "")
        self.assertEqual([x["period"] for x in data.history],
                         [f"999{s:06d}" for s in range(6, 11)])
        self.assertEqual((data.first_period, data.last_period, data.last_date),
                         ("999000006", "999000010", "2001-01-11"))
        self.assertEqual(data.history[-1], {
            "period": "999000010", "date": "2001-01-11", "main": [11, 17, 23, 29, 35, 41],
            "extra": 47})
        self.assertTrue(data.stale)
        self.assertFalse(data.newer_unverified)
        response = generate({"game": "L", "m": 1, "seed": 1, "history": list(data.history)})
        self.assertEqual(response.history_hash, data.history_hash)

    def test_recent_data_is_not_stale_and_missing_extra_stays_missing(self) -> None:
        today = datetime.now(timezone.utc).date()
        frame = abstract_frame([1, 2], start=today - timedelta(days=4))
        frame.loc[1, "extra"] = pd.NA
        frame["content_sha256"] = draws._row_hashes(frame)
        write(self.root, frame)
        data = self.load()
        self.assertEqual(data.problem, "")
        self.assertFalse(data.stale)
        self.assertIsNone(data.history[-1]["extra"])

    def test_conflicting_later_period_is_flagged(self) -> None:
        other = abstract_frame([3], source="abstract-test")
        other.loc[0, "m1"] = 2
        other["content_sha256"] = draws._row_hashes(other)
        write(self.root, pd.concat([abstract_frame([1, 2, 3]), other]))
        data = self.load()
        self.assertEqual(data.last_period, "999000002")
        self.assertTrue(data.newer_unverified)

    def test_missing_directory_and_file(self) -> None:
        self.assert_unusable(local_data.load(str(self.root / "absent"), "L"), "找不到")
        self.assert_unusable(self.load(), "缺少 observations/draws_L.csv")
        write(self.root, abstract_frame([1]))
        self.assert_unusable(self.load("P"), "缺少 observations/draws_P.csv")

    def test_damaged_files(self) -> None:
        good = abstract_frame([1, 2, 3])
        text = good.to_csv(index=False)
        header = text.splitlines()[0]

        def rehashed(column: str, value: object) -> bytes:
            frame = good.copy()
            frame.loc[1, column] = value
            frame["content_sha256"] = draws._row_hashes(frame)
            return frame.to_csv(index=False).encode()

        changed = good.copy()
        changed.loc[1, "m6"] = 49
        cases = {
            "雜湊不符": changed.to_csv(index=False).encode(),
            "檔案格式不符": b"a,b\n1,2\n",
            "壞檔": b"\xff\xfe\x00 not text",
            "沒有任何期別": (header + "\n").encode(),
            "其他彩種": abstract_frame([1], game="P").to_csv(index=False).encode(),
            "未通過格式檢查": rehashed("m6", 99),
        }
        extra_cases = [b"", rehashed("draw_date", "not-a-date"), rehashed("m1", pd.NA),
                       text.replace("999000002,", "999000002,x,").encode(),
                       good.assign(m1="x").to_csv(index=False).encode()]
        for reason, content in [*cases.items(), *(("壞檔", c) for c in extra_cases)]:
            with self.subTest(reason=reason, content=content[-60:]):
                write(self.root, content)
                self.assert_unusable(self.load(), reason)

    def test_no_verified_segment(self) -> None:
        write(self.root, abstract_frame([1, 2], source="abstract-unregistered"))
        self.assert_unusable(self.load(), "沒有已驗證的連續區段")

    def test_read_errors_do_not_escape(self) -> None:
        write(self.root, abstract_frame([1]))
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("denied")):
            self.assert_unusable(self.load(), "無法讀取")

    def test_short_history_message_does_not_claim_there_is_no_data(self) -> None:
        self.assertIn("尚無", translate("S07: needs 50 periods of history, got 0"))
        self.assertNotIn("尚無", translate("S07: needs 50 periods of history, got 5"))

    def test_downloads_hold_no_draw_data(self) -> None:
        write(self.root, abstract_frame(list(range(1, 61))))
        data = self.load()
        request = {"game": "L", "m": 1, "seed": 1, "history": list(data.history),
                   "previous_draw": None}
        records = from_result(request, generate(request))
        self.assertEqual(records[0]["previous_source"], "history")
        for text in (to_json(records), to_csv(records)):
            self.assertNotIn(data.last_period, text)
            self.assertNotIn(data.last_date, text)
            self.assertNotIn('"history"' + ":[", text)
        self.assertIsNone(records[0]["previous_draw"])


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

    def test_history_reaches_selection_and_pass_counts(self) -> None:
        write(self.root, abstract_frame(list(range(1, 601))))
        with mock.patch("lotto_studio.ui.selection.generate", wraps=generate) as engine, \
                mock.patch("lotto_studio.ui.pass_ratio.count_passes", wraps=count_passes) as count:
            app = self.start(self.root)
            self.assertEqual(app.info[0].value, LOCAL_DATA_NOTICE)
            self.assertTrue(any("600 期" in i.value and "資料截止 2002-08-24" in i.value
                                for i in app.info))
            self.assertFalse(any(NOT_ENABLED in c.value for c in app.caption))
            self.assertTrue(any("超過 7 天" in w.value for w in app.warning))
            self.assertFalse(any("需要上一期號碼" in i.value for i in app.info))
            self.press(app, "產生號碼")
            sent = engine.call_args.args[0]
            self.assertEqual((len(sent["history"]), sent["previous_draw"]), (600, None))
            response = app.session_state["last_result"][1]
            self.assertEqual(response.suspended, [])
            self.assertEqual(response.previous_source, "history")
            self.press(app, "計算通過比例")
            self.assertEqual(len(count.call_args.args[0]["history"]), 600)
            self.assertFalse(any(len(k) > 5000 for k in app.session_state["pass_cache"]))

            # the other game has no file: it says why and works as without data
            app.radio(key="w_game").set_value("P").run()
            self.assertTrue(any("缺少 observations/draws_P.csv" in w.value for w in app.warning))
            self.assertTrue(any(NOT_ENABLED in c.value for c in app.caption))
            self.press(app, "產生號碼")
            self.assertNotIn("history", engine.call_args.args[0])

    def test_bad_data_is_a_warning_not_an_error(self) -> None:
        write(self.root, b"broken")
        app = self.start(self.root)
        self.assertEqual([e.value for e in app.exception], [])
        self.assertTrue(any("本機資料未載入：壞檔" in w.value for w in app.warning))
        self.press(app, "產生號碼")
        self.assertNotIn("history", app.session_state["last_result"][0])
        self.assertIn("S06", [s.condition for s in app.session_state["last_result"][1].suspended])

    def test_server_open_to_other_machines_loads_nothing(self) -> None:
        write(self.root, abstract_frame([1, 2]))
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

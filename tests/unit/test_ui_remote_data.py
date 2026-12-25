"""The app reading an encrypted bundle behind the owner gate (T-81).

Every input is the ABSTRACT TEST VALUE of test_ui_local_data with made-up source
facts, a fixed fake key and a made-up owner; none of it is a draw record. The
transfer allow list is patched only to make the fixture bundle.
"""
from __future__ import annotations

import base64
import os
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

import test_ui_local_data as fixtures
from test_ui_attribution import CDN, DIRECT, manifest, record, rows
from test_ui_owner_gate import SECRETS, USER
from test_ui_stats_page import PageBase
from lotto_studio.data import blobstore, bundle, publish
from lotto_studio.domain.models import PassCounts, Status
from lotto_studio.ui import local_data, owner_gate, pass_ratio
from lotto_studio.ui.texts import REMOTE_DATA_NOTICE

KEY_TEXT = base64.b64encode(bytes(range(32))).decode()  # test key only
SHA = "0123456789" * 4
FLOOR = "2000-01-01T00:00:00Z"


class RemoteBase(PageBase):
    def setUp(self) -> None:
        super().setUp()  # self.root is the publisher's data directory
        for game in ("L", "P"):
            fixtures.write(self.root, rows(DIRECT, 60, game), game)
        manifest(self.root, record(DIRECT, f"{CDN}/a.zip"),
                 record("data.gov.tw:72921:index", "https://data.gov.tw/abstract", "d"))
        temp = fixtures.tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.server = Path(temp.name)
        self.floor = self.server / "floor"
        self.floor.write_text(FLOOR + "\n", "ascii")
        self.store = blobstore.DirectoryStore(self.server / "store")
        self.publish()
        self.env = {local_data.BUNDLE_ENV_VAR: str(self.server / "store"),
                    local_data.KEY_ENV_VAR: KEY_TEXT,
                    local_data.FLOOR_ENV_VAR: str(self.floor)}

    def publish(self) -> None:
        with mock.patch.object(publish, "CLOUD_TRANSFER_ALLOWED", frozenset({DIRECT})):
            publish.publish(self.root, self.store, KEY_TEXT, SHA)

    def remote(self, page: str, user: dict = USER, env: dict | None = None) -> AppTest:
        fixtures.set_server_address(self, "0.0.0.0")  # a deployment, not loopback
        patch = mock.patch.dict(os.environ, self.env if env is None else env)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop(local_data.ENV_VAR, None)
        app = AppTest.from_file(str(fixtures.ROOT / "streamlit_app.py"), default_timeout=180)
        app.user = dict(user)
        for key, value in SECRETS.items():
            app.secrets[key] = value
        app.run()
        if page != "策略選號":
            app.segmented_control(key="w_page").set_value(page).run()
        return app

    def warnings(self, app: AppTest) -> str:
        self.assert_clean(app)
        return "\n".join(w.value for w in app.warning)

    def assert_no_data(self, app: AppTest, reason: str) -> None:
        self.assertIn(f"遠端資料未載入：{reason}", self.warnings(app))
        self.assertFalse(any("連續區段" in i.value for i in app.info))
        self.assertFalse(any("資料來源顯名" in c.value for c in app.caption))
        self.assertEqual((len(app.table), len(app.code)), (0, 0))


class RemoteTest(RemoteBase):
    def test_owner_sees_the_same_attribution_as_local_and_nothing_is_stored(self) -> None:
        def texts(app: AppTest) -> list[str]:
            self.assert_clean(app)
            return [*(m.value for m in app.markdown), *(c.value for c in app.code),
                    *(c.value for c in app.caption if "資料來源顯名" in c.value)]

        local = texts(self.open("資料健康"))
        local_stats = texts(self.open("歷史統計"))
        before = fixtures.snapshot(self.server)
        health = self.remote("資料健康")
        self.assertEqual(texts(health), local)
        for part in (f"{CDN}/a.zip", "a" * 64, "d" * 64, "取得時間（UTC）"):
            self.assertIn(part, "\n".join(local))
        self.assertEqual(health.info[0].value, REMOTE_DATA_NOTICE)
        self.assertEqual(texts(self.remote("歷史統計")), local_stats)
        after = fixtures.snapshot(self.server)
        changed = {name for name in {*before, *after} if before.get(name) != after.get(name)}
        self.assertEqual(changed - {"."}, {"floor"})  # only the floor was written
        self.assertGreater(self.floor.read_text("ascii").strip(), FLOOR)

    def test_without_the_gate_nothing_is_opened(self) -> None:
        cases = (({"is_logged_in": False}, owner_gate.NOT_LOGGED_IN),
                 (USER | {"email": "other@example.test"}, owner_gate.NOT_OWNER),
                 (USER | {"iat": 0}, owner_gate.STALE_LOGIN))
        for user, reason in cases:
            for page in ("策略選號", "歷史統計", "策略回測", "資料健康"):
                with self.subTest(reason=reason, page=page), \
                        mock.patch.object(bundle, "unpack") as unpack, \
                        mock.patch.object(blobstore.DirectoryStore, "get") as get:
                    app = self.remote(page, user)
                    self.assertIn(reason, self.warnings(app))
                    self.assertIn(reason, [i.value for i in app.info])
                    self.assertEqual((len(app.code), unpack.call_count, get.call_count),
                                     (0, 0, 0))
                    self.assertFalse(any("連續區段" in i.value for i in app.info))
        self.assertEqual(self.floor.read_text("ascii").strip(), FLOOR)

    def test_logout_hides_the_draws_at_once(self) -> None:
        """Streamlit's own st.logout(); the browser's redirect is not part of AppTest."""
        for page in ("策略選號", "歷史統計", "策略回測", "資料健康"):
            with self.subTest(page=page):
                app = self.remote(page)
                self.assertTrue(any("999000060" in str(e.value) for kind in (
                    app.info, app.caption, app.table) for e in kind))
                if page == "策略選號":
                    next(b for b in app.button if b.label == "產生號碼").click()
                    app.run()
                app.button(key="owner_logout").click().run()
                self.assert_no_data(app, owner_gate.NOT_LOGGED_IN)
                shown = "\n".join(str(e.value) for kind in (
                    app.info, app.caption, app.markdown, app.warning, app.success)
                    for e in kind)
                self.assertNotIn("999000060", shown)
                self.assertNotIn("第 1 注", shown)
                self.assertNotIn("last_result", app.session_state)

    def test_no_logout_button_without_remote_data(self) -> None:
        app = self.open("資料健康")  # local directory: no login is involved
        self.assertFalse(any(b.label in ("登入", "登出") for b in app.button))

    def test_no_secrets_at_all_denies(self) -> None:
        with mock.patch.dict(os.environ, self.env):
            self.assertEqual(local_data.current("L").problem, owner_gate.NOT_CONFIGURED)
            self.assertEqual(local_data.current_health("L").problem, owner_gate.NOT_CONFIGURED)

    def test_fail_closed(self) -> None:
        good = self.store.path.read_bytes()
        tampered = good[:-1] + bytes([good[-1] ^ 1])
        other_key = base64.b64encode(bytes(32)).decode()
        future = bundle.pack({n: b"x" for n in bundle.MEMBERS}, SHA, bytes(range(32)),
                             "9999-12-31T23:59:59Z")
        cases = {
            "NoBundle": (None, {}, FLOOR),
            "AuthenticationFailed": (tampered, {}, FLOOR),
            "BadKey": (good, {local_data.KEY_ENV_VAR: ""}, FLOOR),
            "StaleBundle": (good, {}, "9000-01-01T00:00:00Z"),
            "FutureBundle": (future, {}, FLOOR),
            "NoFloor": (good, {local_data.FLOOR_ENV_VAR: ""}, FLOOR),
        }
        runs = [(name, *case, local_data.REFUSALS[name]) for name, case in cases.items()]
        runs.append(("other key", good, {local_data.KEY_ENV_VAR: other_key}, FLOOR,
                     local_data.REFUSALS["AuthenticationFailed"]))
        runs.append(("not a bundle", b"junk" * 20, {}, FLOOR, "資料包格式不符"))
        for name, blob, env, floor, reason in runs:
            with self.subTest(name=name):
                self.store.path.unlink(missing_ok=True)
                if blob is not None:
                    self.store.path.write_bytes(blob)
                self.floor.write_text(floor, "ascii")
                app = self.remote("資料健康", env=self.env | env)
                self.assert_no_data(app, reason)
                shown = self.warnings(app)
                for secret in (str(self.server), KEY_TEXT, other_key):
                    self.assertNotIn(secret, shown)
                self.assertEqual(self.floor.read_text("ascii"), floor)

    def test_a_floor_inside_the_store_is_refused(self) -> None:
        inside = self.store.path.parent / "floor"
        inside.write_text(FLOOR + "\n", "ascii")
        app = self.remote("資料健康", env=self.env | {local_data.FLOOR_ENV_VAR: str(inside)})
        self.assert_no_data(app, local_data.FLOOR_IN_STORE)
        self.assertEqual(inside.read_text("ascii"), FLOOR + "\n")

    def test_the_local_directory_is_not_a_fallback(self) -> None:
        self.store.path.unlink()
        fixtures.set_server_address(self, "localhost")
        with mock.patch.dict(os.environ, self.env | {local_data.ENV_VAR: str(self.root)}), \
                mock.patch.object(owner_gate, "reason", return_value=""):
            self.assertEqual(local_data.current("L").problem, local_data.REFUSALS["NoBundle"])

    def test_results_from_the_draws_are_dropped_when_access_ends(self) -> None:
        app = self.remote("策略選號")
        next(b for b in app.button if b.label == "產生號碼").click()
        app.run()
        self.assert_clean(app)
        self.assertEqual(len(app.session_state["last_result"][0]["history"]), 60)
        app.session_state["backtest_result"] = {}
        app.session_state["pass_cache"] = {"{}": None, "{}0af": None}  # without, with data
        self.store.path.unlink()
        app.run()
        for key in ("last_result", "backtest_result"):
            self.assertNotIn(key, app.session_state)
        self.assertEqual(list(app.session_state["pass_cache"]), ["{}"])
        self.assertIn("找不到資料包", self.warnings(app))

    def test_a_real_pass_ratio_entry_is_dropped_when_access_ends(self) -> None:
        """Ties the key pass_ratio writes to the rule by which _forget finds it."""
        counted = PassCounts(error=Status.UNKNOWN)
        with mock.patch.object(pass_ratio, "count_passes", return_value=counted) as count:
            app = self.remote("策略選號")
            next(b for b in app.button if b.label == "計算通過比例").click()
            app.run()
        self.assertEqual(len(count.call_args.args[0]["history"]), 60)
        self.assertEqual(len(app.session_state["pass_cache"]), 1)
        self.store.path.unlink()
        app.run()
        self.assertEqual(len(app.session_state["pass_cache"]), 0)


class BundleOffTest(unittest.TestCase):
    def test_unset_or_blank_variable_is_local_mode(self) -> None:
        for value in ("", "  "):
            with self.subTest(value=value), mock.patch.dict(
                    os.environ, {local_data.BUNDLE_ENV_VAR: value}):
                self.assertFalse(local_data.remote())
                self.assertIsNone(local_data.current("L"))


if __name__ == "__main__":
    unittest.main()

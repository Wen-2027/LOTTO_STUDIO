"""The bundle a browser brings, from the server's side (T-81, D-081).

Every input is the ABSTRACT TEST VALUE of test_ui_local_data with made-up source
facts, a fixed fake key and a made-up repository name; none of it is a draw record.
The transfer allow list is patched only to make the fixture bundle. What the browser
does is played here by decrypted(); remote.js itself needs a real browser.
"""
from __future__ import annotations

import base64
import contextlib
import io
import logging
import os
import re
import unittest
from pathlib import Path
from unittest import mock

import streamlit as st
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from streamlit.testing.v1 import AppTest

import test_ui_local_data as fixtures
from test_ui_attribution import CDN, DIRECT, manifest, record, rows
from test_ui_stats_page import PageBase
from lotto_studio.data import blobstore, bundle, publish, reader
from lotto_studio.domain.models import PassCounts, Status
from lotto_studio.ui import local_data, pass_ratio, remote
from lotto_studio.ui.texts import REMOTE_DATA_NOTICE

KEY = bytes(range(32))  # test key only
KEY_TEXT = base64.b64encode(KEY).decode()
SHA = "0123456789" * 4
FLOOR = "2000-01-01T00:00:00Z"
REPO = "made-up-owner/made-up-data"
PAGES = ("策略選號", "歷史統計", "策略回測", "歷史對獎", "資料健康")


def decrypted(blob: bytes, key: bytes = KEY) -> dict[str, object]:
    """remote.js's message for this ciphertext."""
    head, start = blob[:len(bundle.HEADER)], len(bundle.HEADER) + bundle.NONCE_BYTES
    plain = AESGCM(key).decrypt(blob[len(head):start], blob[start:], head)
    return {"plain": base64.b64encode(plain).decode(), "late": 0}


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
        self.store = blobstore.DirectoryStore(self.server / "store")
        self.env = {remote.REPO_ENV_VAR: REPO, remote.MIN_TIME_ENV_VAR: FLOOR,
                    remote.VERIFY_KEY_ENV_VAR: bundle.verify_key(KEY)}
        for patch in (mock.patch.object(reader.MemoryFloor, "newest", ""),
                      mock.patch.object(reader, "EARLIEST_MINIMUM", FLOOR)):  # made-up dates
            patch.start()
            self.addCleanup(patch.stop)

    def bundle(self) -> bytes:
        """What the NAS would send."""
        with mock.patch.object(publish, "CLOUD_TRANSFER_ALLOWED", frozenset({DIRECT})):
            publish.publish(self.root, self.store, KEY_TEXT, SHA)
        return self.store.get()

    def packed(self, created_at: str, key: bytes = KEY) -> bytes:
        members = {n: (self.root / n).read_bytes() for n in bundle.MEMBERS}
        return bundle.pack(members, SHA, key, created_at)

    @contextlib.contextmanager
    def session(self, state: dict | None = None):
        """One session's state, the settings in place."""
        state = {} if state is None else state
        with mock.patch.dict(os.environ, self.env), \
                mock.patch.object(st, "session_state", state):
            os.environ.pop(local_data.ENV_VAR, None)
            yield state

    def tell(self, app: AppTest, message: object) -> None:
        """The browser's message arrives in the session of `app`."""
        state = {k: app.session_state[k] for k in ("last_result", "backtest_result", "pass_cache",
                                                   "remote_held", "remote_seen")
                 if k in app.session_state}
        before = set(state)
        with self.session(state):
            remote.receive(message)
        for key in before - set(state):
            del app.session_state[key]
        for key, value in state.items():
            app.session_state[key] = value

    def remote(self, page: str, message: object = None, env: dict | None = None) -> AppTest:
        fixtures.set_server_address(self, "0.0.0.0")  # a deployment, not loopback
        patch = mock.patch.dict(os.environ, self.env if env is None else env)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop(local_data.ENV_VAR, None)
        app = AppTest.from_file(str(fixtures.ROOT / "streamlit_app.py"), default_timeout=180)
        if message is not None:
            self.tell(app, message)
        app.run()
        if page != "策略選號":
            app.segmented_control(key="w_page").set_value(page).run()
        return app

    def warnings(self, app: AppTest) -> str:
        self.assert_clean(app)
        return "\n".join(w.value for w in app.warning)

    def shown(self, app: AppTest) -> str:
        return "\n".join(str(e.value) for kind in (
            app.info, app.caption, app.markdown, app.warning, app.error, app.success, app.table,
            app.code) for e in kind)

    def assert_no_data(self, app: AppTest, reason: str) -> None:
        self.assertIn(f"遠端資料未載入：{reason}", self.warnings(app))
        self.assertNotIn("9990000", self.shown(app))
        self.assertFalse(any("資料來源顯名" in c.value for c in app.caption))


class RemoteTest(RemoteBase):
    def test_same_pages_as_with_local_data_and_nothing_is_stored(self) -> None:
        def texts(app: AppTest) -> list[str]:
            self.assert_clean(app)
            return [*(m.value for m in app.markdown), *(c.value for c in app.code),
                    *(c.value for c in app.caption if "資料來源顯名" in c.value)]

        local, local_stats = texts(self.open("資料健康")), texts(self.open("歷史統計"))
        message = decrypted(self.bundle())
        before = fixtures.snapshot(self.server)
        health = self.remote("資料健康", message)
        got = texts(health)
        self.assertLessEqual(set(local), set(got))
        for part in (f"{CDN}/a.zip", "a" * 64, "d" * 64, "取得時間（UTC）"):
            self.assertIn(part, "\n".join(local))
        for part in ("遠端資料包", "防回放限制", "重新啟動", FLOOR, SHA):
            self.assertIn(part, self.shown(health).replace("\\", ""))
        self.assertEqual(list(health.info), [])  # the first screen is the page's own
        self.assertEqual(texts(self.remote("歷史統計", message)), local_stats)
        self.assertEqual(fixtures.snapshot(self.server), before)

    def test_a_visitor_without_a_bundle_sees_none_on_any_page(self) -> None:
        self.remote("策略選號", decrypted(self.bundle()))  # another session holds the data
        for message, reason in ((None, remote.WAITING), ({"gone": "setup"}, remote.GONE["setup"])):
            for page in PAGES:
                with self.subTest(page=page, reason=reason):
                    app = self.remote(page, message)
                    self.assertNotIn("9990000", self.shown(app))
                    if page != "歷史對獎":
                        self.assert_no_data(app, reason)

    def test_when_access_ends_the_draws_and_their_results_go(self) -> None:
        for gone in ("logout", "token", "missing", "key", "old"):
            with self.subTest(gone=gone):
                app = self.remote("策略選號", decrypted(self.bundle()))
                next(b for b in app.button if b.label == "產生號碼").click()
                app.run()
                self.assertEqual(len(app.session_state["last_result"][0]["history"]), 60)
                self.assertIn("999000060", self.shown(app))
                app.session_state["backtest_result"] = {}
                app.session_state["pass_cache"] = {"{}": None, "{}0af": None}  # without, with data
                self.tell(app, {"gone": gone})
                app.run()
                self.assert_no_data(app, remote.GONE[gone])
                self.assertNotIn("第 1 注", self.shown(app))
                for key in ("last_result", "backtest_result", "remote_held"):
                    self.assertNotIn(key, app.session_state)
                self.assertEqual(list(app.session_state["pass_cache"]), ["{}"])

    def test_a_real_pass_ratio_entry_is_dropped_when_access_ends(self) -> None:
        """Ties the key pass_ratio writes to the rule by which _drop finds it."""
        counted = PassCounts(error=Status.UNKNOWN)
        with mock.patch.object(pass_ratio, "count_passes", return_value=counted) as count:
            app = self.remote("策略選號", decrypted(self.bundle()))
            next(b for b in app.button if b.label == "計算通過比例").click()
            app.run()
        self.assertEqual(len(count.call_args.args[0]["history"]), 60)
        self.assertEqual(len(app.session_state["pass_cache"]), 1)
        self.tell(app, {"gone": "token"})
        self.assertEqual(len(app.session_state["pass_cache"]), 0)

    def test_the_local_directory_is_not_a_fallback(self) -> None:
        fixtures.set_server_address(self, "localhost")
        with self.session(), mock.patch.dict(os.environ, {local_data.ENV_VAR: str(self.root)}):
            self.assertEqual(local_data.current("L").problem, remote.WAITING)
            self.assertEqual(local_data.current_health("L").problem, remote.WAITING)


class ReceiveTest(RemoteBase):
    """receive() believes the signature and nothing else."""

    def problem(self) -> str:
        return local_data.current("L").problem

    def refuse(self, message: object, reason: str) -> None:
        """Refused, whatever was held is dropped, and the floor has not moved."""
        with self.session() as state:
            remote.receive(decrypted(self.packed("2001-01-01T00:00:00Z")))
            self.assertEqual(self.problem(), "")
            remote.receive(message)
            self.assertEqual(self.problem(), reason)
            self.assertNotIn("remote_held", state)
        self.assertEqual(reader.MemoryFloor.newest, "2001-01-01T00:00:00Z")

    def test_forged_messages(self) -> None:
        good = decrypted(self.packed("2001-02-01T00:00:00Z"))
        plain = base64.b64decode(good["plain"])

        def message(content: bytes, **claims: object) -> dict[str, object]:
            return {"plain": base64.b64encode(content).decode(), **claims}

        signature, bad = remote.REFUSALS["BadSignature"], remote.BAD_BUNDLE
        claims = {"verified": True, "created_at": "2001-02-01T00:00:00Z", "late": 0, "seen": "x"}
        other = decrypted(self.packed("2001-02-01T00:00:00Z", bytes(32)), bytes(32))
        cases = (
            (message(plain[:-1] + b"!", **claims), signature),
            (message(plain[64:], **claims), signature),  # version 3: no signature
            (message(bytes(64) + plain[64:], **claims), signature),
            (other | claims, signature),
            (message(b"", **claims), signature),
            ({"plain": "not base64!"}, bad), ({"plain": None}, bad), ({"plain": [1]}, bad),
            ({"plain": plain}, bad), ({"plain": "A" * (4 * (bundle.MAX_PLAIN // 3) + 8)}, bad),
            (decrypted(self.packed("9999-12-31T23:59:59Z")) | claims,
             remote.REFUSALS["FutureBundle"]),
            (decrypted(self.packed("2000-12-31T00:00:00Z")) | claims,
             remote.REFUSALS["StaleBundle"]),
            ({"gone": "anything"}, remote.GONE["odd"]), ({"gone": ["key"]}, remote.GONE["odd"]),
            (good | {"gone": "token"}, remote.GONE["token"]),
        )
        for sent, reason in cases:
            with self.subTest(sent=str(sent)[:60], reason=reason):
                reader.MemoryFloor.newest = ""
                self.refuse(sent, reason)

    def test_an_oversized_text_is_not_decoded(self) -> None:
        with self.session(), mock.patch.object(base64, "b64decode") as decode:
            remote.receive({"plain": "A" * (4 * (bundle.MAX_PLAIN // 3) + 8)})
        # the settings' public key is the one thing decoded
        self.assertEqual([len(c.args[0]) for c in decode.call_args_list], [44])

    def test_messages_that_say_nothing(self) -> None:
        with self.session() as state:
            for message in (None, "", 1, [], {}, {"late": 5}, {"held": True}):
                remote.receive(message)
                self.assertNotIn("remote_held", state)

    def test_the_claimed_delay_is_only_shown(self) -> None:
        sent = decrypted(self.packed("2001-01-01T00:00:00Z"))
        with self.session():
            for late, minutes in ((0, 0), (12, 12), (1440, 1440), (1441, 0), (-5, 0), ("7", 0),
                                  (True, 0), (None, 0), (1e9, 0)):
                with self.subTest(late=late):
                    remote.receive(sent | {"late": late})
                    self.assertEqual(remote.current()[1:], (minutes, ""))
            remote.receive({"late": 30})
            self.assertIn("瀏覽器回報", local_data.current("L").notes[0])
            remote.receive({"late": 0})
            self.assertEqual(remote.current()[1:], (0, ""))
        self.assertEqual(reader.MemoryFloor.newest, "2001-01-01T00:00:00Z")

    def test_replay(self) -> None:
        old, new = (decrypted(self.packed(t)) for t in ("2001-01-01T00:00:00Z",
                                                        "2001-02-01T00:00:00Z"))
        stale = remote.REFUSALS["StaleBundle"]
        with self.session():
            for message, problem in ((old, ""), (new, ""), (old, stale), (new, "")):
                remote.receive(message)
                self.assertEqual(self.problem(), problem)
        with self.session():  # another session of the same process
            remote.receive(old)
            self.assertEqual(self.problem(), stale)
        reader.MemoryFloor.newest = ""  # a restart: the residual risk the page states
        with self.session():
            remote.receive(old)
            self.assertEqual(self.problem(), "")
            reader.MemoryFloor.newest = ""
            self.env[remote.MIN_TIME_ENV_VAR] = "2001-02-01T00:00:00Z"  # raised
        with self.session():
            remote.receive(old)
            self.assertEqual(self.problem(), stale)

    def test_sessions_do_not_see_each_other(self) -> None:
        with self.session() as one:
            remote.receive(decrypted(self.packed("2001-01-01T00:00:00Z")))
            self.assertEqual(self.problem(), "")
        with self.session():
            self.assertEqual(self.problem(), remote.WAITING)
            remote.receive({"gone": "logout"})
        with self.session(one):
            self.assertEqual(self.problem(), "")
        source = Path(remote.__file__).read_text("utf-8")
        for word in ("cache_data", "cache_resource", "write_", "open(", "logging", "print("):
            self.assertNotIn(word, source.replace("bundle.open_plain(", ""))
        kept = [v for v in vars(remote).values() if isinstance(v, (dict, list, bundle.Bundle))]
        self.assertFalse(any(isinstance(x, bytes) or "9990000" in str(x) for x in kept))

    def test_twelve_hours_at_most(self) -> None:
        with self.session() as state, mock.patch.object(remote.time, "monotonic") as clock:
            clock.return_value = 1000.0
            remote.receive(decrypted(self.packed("2001-01-01T00:00:00Z")))
            clock.return_value += remote.HOLD_SECONDS - 1
            remote.receive({"late": 5})  # does not prolong it
            self.assertEqual(self.problem(), "")
            state["backtest_result"] = {}
            clock.return_value += 1
            for _ in range(2):  # the reason stays
                self.assertEqual(self.problem(), remote.EXPIRED)
            self.assertEqual((state["remote_seen"], "remote_held" in state,
                              "backtest_result" in state), ("", False, False))

    def test_a_refused_bundle_is_remembered_so_that_it_is_not_sent_again(self) -> None:
        sent = decrypted(self.packed("9999-12-31T23:59:59Z"))
        with self.session() as state:
            remote.receive(sent)
            self.problem()
            self.assertEqual(state["remote_seen"], base64.b64decode(sent["plain"])[:64].hex())


class SettingsTest(RemoteBase):
    def test_all_three_settings_or_nothing(self) -> None:
        texts = remote.BAD_SETTINGS
        cases = (*((name, "", key) for name, key in (
            (remote.REPO_ENV_VAR, "BadRepoName"), (remote.MIN_TIME_ENV_VAR, "BadMinTime"),
            (remote.VERIFY_KEY_ENV_VAR, "BadKey"))),
            (remote.REPO_ENV_VAR, "no-slash", "BadRepoName"),
            (remote.REPO_ENV_VAR, "Wen-2027/LOTTO_STUDIO", "BadRepoName"),
            (remote.MIN_TIME_ENV_VAR, "2001-01-01", "BadMinTime"),
            (remote.MIN_TIME_ENV_VAR, "1999-01-01T00:00:00Z", "BadMinTime"),
            (remote.VERIFY_KEY_ENV_VAR, KEY_TEXT, "BadKey"),  # the bundle key itself
            (remote.VERIFY_KEY_ENV_VAR, "ed25519:AAAA", "BadKey"))
        message = decrypted(self.bundle())
        for name, value, reason in cases:
            with self.subTest(name=name, value=value):
                app = self.remote("資料健康", message, self.env | {name: value})
                self.assert_no_data(app, texts[reason])
                self.assertIn(texts[reason], [e.value for e in app.error])
                if value:
                    self.assertNotIn(value, self.shown(app))

    def test_a_secret_left_in_the_settings_stops_it(self) -> None:
        message = decrypted(self.bundle())
        value = "made-up-" + "s" * 30
        for name in remote.SECRET_NAMES:
            with self.subTest(name=name):
                app = self.remote("資料健康", message, self.env | {name: value})
                self.assert_no_data(app, remote.SECRETS_PRESENT)
                self.assertNotIn(value, self.shown(app))
                os.environ.pop(name, None)
        with self.session(), mock.patch.object(remote.st, "secrets") as secrets:
            secrets.load_if_toml_exists.return_value = True
            secrets.__contains__.side_effect = lambda name: name == "auth"  # st.login's
            remote.receive(message)
            self.assertEqual(remote.current(), (None, 0, remote.SECRETS_PRESENT))

    def test_unset_or_blank_is_local_mode(self) -> None:
        with mock.patch.dict(os.environ, {remote.REPO_ENV_VAR: "  "}):
            self.assertFalse(local_data.remote())
            self.assertIsNone(local_data.current("L"))

    def test_nothing_private_is_shown_or_logged(self) -> None:
        logged, output, shown = [], io.StringIO(), []
        handle = logging.Logger.handle

        def record_log(logger: logging.Logger, entry: logging.LogRecord) -> None:
            logged.append(logging.Formatter().format(entry))
            handle(logger, entry)

        good = decrypted(self.bundle())
        with mock.patch.object(logging.Logger, "handle", record_log), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            for message in (good, {"plain": "x" * 50}, {"gone": "token"}, {"gone": KEY_TEXT}):
                shown.append(self.shown(self.remote("資料健康", message)))
        self.assertIn("999000060", shown[0].replace("\\", ""))
        self.assertNotIn("999000060", "\n".join([*logged, output.getvalue()]))
        for private in (KEY_TEXT, REPO.split("/")[1], good["plain"][:40]):
            self.assertNotIn(private, "\n".join([*shown, *logged, output.getvalue()]))


class ScriptTest(unittest.TestCase):
    """What can be seen in remote.js without a browser."""

    SOURCE = Path(remote.__file__).with_name("remote.js").read_text("utf-8")

    def test_one_host_and_nothing_loaded_from_elsewhere(self) -> None:
        self.assertEqual(set(re.findall(r"https?://[^\"'`\s]+", self.SOURCE + remote._HTML
                                        + remote._CSS)), {"https://api.github.com"})
        for word in ("import(", "import ", "<script", "eval(", "innerHTML", "localStorage",
                     "sessionStorage", "document.cookie", "console.", "XMLHttpRequest",
                     "sendBeacon", "location"):
            self.assertNotIn(word, self.SOURCE)
        self.assertEqual(self.SOURCE.count("fetch("), 1)

    def test_messages_hold_no_token_or_key(self) -> None:
        self.assertEqual(self.SOURCE.count("setTriggerValue"), 1)
        sent = re.findall(r"\bsend\((\{.*?\})\)", self.SOURCE)
        self.assertEqual(sorted(sent), ['{gone: "logout"}', "{gone: code}", "{late}",
                                        "{plain: base64(plain), late}"])

    def test_both_sides_agree(self) -> None:
        self.assertIn(f'HEADER = "LSBUNDLE\\x{bundle.HEADER[-1]:02d}", NONCE = '
                      f"{bundle.NONCE_BYTES}, SIGNATURE = {bundle.SIGNATURE_BYTES};", self.SOURCE)
        codes = set(re.findall(r'new Stop\("(\w+)"\)|code: "(\w+)"|: "(\w+)"\}\[status\]',
                               self.SOURCE))
        used = {c for group in codes for c in group if c} | {"token", "denied"}
        probed = {"writes", "reads", "unclear"}
        self.assertLessEqual(probed, set(re.findall(r'"(\w+)"', self.SOURCE)))
        self.assertEqual(used - {"ok", "same"} - probed,
                         set(remote.GONE) - {"logout", "unmarked"})
        self.assertIn('LOGOUTS = ["logout", "kept", "unmarked"];', self.SOURCE)

    def test_the_key_is_kept_only_as_one_that_decrypts_and_cannot_be_exported(self) -> None:
        self.assertEqual(re.findall(r"crypto\.subtle\.(\w+)", self.SOURCE), ["decrypt", "importKey"])
        self.assertIn('importKey("raw", raw, "AES-GCM", false, ["decrypt"])', self.SOURCE)
        self.assertEqual(sorted(re.findall(r"kv\.put\((.+), (?:\"(\w+)\"|name)\)", self.SOURCE)),
                         [("true", "out"), ("value", ""), ("{etag: answer.etag, blob: answer.blob, "
                          'at: Date.now(), id: ""}', "cache"), ('{token, key, unproven: probe.code !== "reads"}', "auth")])
        self.assertEqual(re.findall(r'\bkeep\("(\w+)", ([\w.]+)\)', self.SOURCE), [
            ("floor", "page.data.floor"), ("cache", "cache"), ("cache", "cache")])

    def test_a_token_that_can_write_is_never_kept_and_an_unclear_one_is_marked(self) -> None:
        """github/docs 4810584, content/rest/using-the-rest-api/troubleshooting-the-rest-api.md
        line 102, with pat_generic from data/variables/product.yml line 128."""
        self.assertIn('NO_RIGHT = "Resource not accessible by personal access token";', self.SOURCE)
        save = self.SOURCE[self.SOURCE.index("async function save()"):]
        read, probe, kept = map(save.index, ('if (answer.code !== "ok") throw', "/git/refs`",
                                             '"auth")'))
        between = save[probe:kept]
        self.assertLess(read, probe)  # a failed read ends it before anything is kept
        self.assertRegex(between, r'if \(probe\.code === "writes"\)\s+return tell\("未保存：')
        self.assertEqual(between.count("probe.code"), 2)  # the other: the mark (D-082)
        self.assertIn("status === 201 || status === 422) return {code: \"writes\"}", self.SOURCE)
        self.assertIn('find("#unproven").hidden = !auth?.unproven;', self.SOURCE)
        self.assertIn(f'<p id="unproven" role="status" hidden>{remote.UNPROVEN}</p>', remote._HTML)
        self.assertIn("唯讀未能由探測確認", remote.UNPROVEN)

    def test_ids_the_script_looks_for_are_in_the_page(self) -> None:
        ids = re.findall(r'\bid="([\w-]+)"', remote._HTML)
        self.assertEqual(len(ids), len(set(ids)))
        looked = set(re.findall(r'"#([\w-]+)"', self.SOURCE))
        self.assertLessEqual({"status", "next", "setup", "ready", "saved"}, looked)
        self.assertLessEqual(looked, set(ids))
        used = re.findall(r'\b(?:for|aria-describedby)="([\w-]+)"', remote._HTML)
        self.assertEqual(sorted(used), ["key", "key-hint", "token", "token-hint"])
        self.assertLessEqual(set(used), set(ids))


class GuidanceTest(unittest.TestCase):
    """What the component tells the owner."""

    def test_every_refusal_says_what_to_do_without_repeating_the_reason(self) -> None:
        reasons = remote.GONE | remote.REFUSALS | {"BadBundle": remote.BAD_BUNDLE}
        self.assertEqual(set(remote.NEXT), set(reasons))
        for code, (title, step) in remote.NEXT.items():
            with self.subTest(code=code):
                self.assertTrue(title.endswith("。"))
                self.assertNotIn(title, reasons[code])
                self.assertNotIn(reasons[code], title + step)
                if code != "setup":  # the form itself is the next step
                    self.assertRegex(step, "請.+。$")
        for name, text in remote.REFUSALS.items():
            self.assertEqual(remote._refused(text), remote.NEXT[name])
        self.assertEqual(remote._refused(remote.BAD_BUNDLE), remote.NEXT["BadBundle"])

    def test_the_form_tells_where_the_secrets_are_and_promises_nothing(self) -> None:
        page = re.sub(r"\s+", "", remote._HTML)
        for part in (REMOTE_DATA_NOTICE, "只存在這台裝置的瀏覽器，不會送到本APP的伺服器",
                     "解密後的開獎資料會送到伺服器", "程式碼由平台送出，技術上讀得到",
                     "只在自己的裝置使用", "換裝置或清除網站資料後，要重新設定",
                     "只貼唯讀權杖，不要貼NAS的寫入權杖"):
            self.assertIn(re.sub(r"\s+", "", part), page)
        everything = remote._HTML + str(remote.NEXT) + str(remote.GONE)
        for word in ("絕對安全", "保證", "符合條款", "正式", "驗收"):
            self.assertNotIn(word, everything)


if __name__ == "__main__":
    unittest.main()

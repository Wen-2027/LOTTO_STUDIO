"""The browser bundle, the parts readable without a session or a bundle (T-81, D-089).

Static reads of remote.js, the form and the texts. The stand-in session, the made-up
repository and the hand-made messages are preserved, not run, under the pending register;
remote.js itself needs a real browser.
"""
from __future__ import annotations

import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.ui import local_data, remote  # noqa: E402
from lotto_studio.data import bundle  # noqa: E402
from lotto_studio.ui.texts import REMOTE_DATA_NOTICE  # noqa: E402


class SettingsTest(unittest.TestCase):
    def test_unset_or_blank_is_local_mode(self) -> None:
        with mock.patch.dict(os.environ, {remote.REPO_ENV_VAR: "  "}):
            self.assertFalse(local_data.remote())
            self.assertIsNone(local_data.current("L"))


class LoadingTest(unittest.TestCase):
    def test_only_waiting_for_the_browser_counts_as_loading(self) -> None:
        """T-230: a reason the browser or the server gave is not "still loading". No bundle,
        key or message is involved: only the reason is stood in for."""
        for why, expected in ((remote.WAITING, True), (remote.EXPIRED, True),
                              (remote.GONE["setup"], False), (remote.BAD_BUNDLE, False)):
            with mock.patch.object(remote, "configured", lambda: True), \
                    mock.patch.object(remote, "current", lambda why=why: (None, 0, why)):
                self.assertIs(local_data.loading(), expected, why)


class ServerSourceTest(unittest.TestCase):
    def test_the_server_module_keeps_nothing(self) -> None:
        """Static only: nothing that caches, writes or logs is named in remote.py."""
        source = Path(remote.__file__).read_text("utf-8")
        for word in ("cache_data", "cache_resource", "write_", "open(", "logging", "print("):
            self.assertNotIn(word, source.replace("bundle.open_plain(", ""))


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

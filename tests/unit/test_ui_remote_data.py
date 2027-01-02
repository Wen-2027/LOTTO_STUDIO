"""The browser bundle, the parts readable without a session or a bundle (T-81, D-089).

Static reads of remote.js, the form and the texts, and the pages while the bundle is
awaited (T-235). The stand-in session, the made-up repository and the hand-made messages are
preserved, not run, under the pending register; remote.js itself needs a real browser.
"""
from __future__ import annotations

import ast
import os
import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from streamlit.runtime.scriptrunner_utils.script_run_context import ScriptRunContext  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from lotto_studio.engine.context import NO_PREVIOUS  # noqa: E402
from lotto_studio.ui import local_data, next_exclusion, pages, remote, results  # noqa: E402
from lotto_studio.data import bundle  # noqa: E402
from lotto_studio.ui.texts import LOADING, LOADING_NOTICE, REMOTE_DATA_NOTICE  # noqa: E402

APP = str(ROOT / "streamlit_app.py")
MISSING = ("缺開獎資料", "尚未啟用", "未載入")  # words for data known to be absent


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


def bought_game() -> None:
    """One game of 我的購號 with no record: a marked record would need a typed period."""
    from lotto_studio.ui import bought_view

    bought_view._game("L", [], [])


class WaitingPagesTest(unittest.TestCase):
    """T-230, T-235: while the browser's bundle is awaited, pages say so and call nothing
    missing. As above, only the server's own waiting reason is stood in for: no bundle, key,
    message or draw. The real transfer and verification are unverified."""

    def setUp(self) -> None:
        for patch in (mock.patch.object(remote, "configured", lambda: True),
                      mock.patch.object(remote, "current", lambda: (None, 0, remote.WAITING))):
            patch.start()
            self.addCleanup(patch.stop)

    def said(self, app: AppTest) -> list[str]:
        self.assertEqual([e.value for e in app.exception], [])
        texts = [e.value for kind in (app.info, app.caption, app.warning, app.error, app.markdown)
                 for e in kind]
        for word in MISSING:
            self.assertEqual([t for t in texts if word in t], [], word)
        return texts

    def test_selection_page_and_its_cards(self) -> None:
        app = AppTest.from_file(APP, default_timeout=180)
        app.session_state["w_layer"] = "advanced"  # the condition cards are drawn there
        app.session_state["w_L_S06_locked"] = True
        texts = self.said(app.run())
        info = [i.value for i in app.info]
        self.assertTrue(any(i.startswith(LOADING_NOTICE) for i in info))  # data status
        self.assertTrue(any(f"{LOADING}，完成後清空時" in i for i in info))  # previous draw
        self.assertIn(":blue-badge[載入中：已鎖定，現在產生會停止選號]", texts)
        self.assertIn(":blue-badge[載入中：現在產生會暫停]", texts)
        self.assertTrue(any(t.startswith(f":blue[{LOADING}。完成前") for t in texts))  # card
        self.assertTrue(any(t.startswith(f"{LOADING}：S06") for t in texts))  # above the cards
        self.assertTrue(any("資料載入中且鎖定：S06" in t for t in texts))  # beside the button
        self.assertEqual([t for t in texts if "缺資料本次不執行" in t or "資料不足" in t], [])

    def test_a_result_made_while_loading_says_so_and_keeps_saying_so(self) -> None:
        """T-246: the engine's answer is unchanged, only its wording."""
        app = AppTest.from_file(APP, default_timeout=180).run()
        next(b for b in app.button if b.label == "產生號碼").click().run()
        for after in (False, True):
            if after:  # the browser then said why it has nothing: no longer loading
                mock.patch.object(remote, "current",
                                  lambda: (None, 0, remote.GONE["setup"])).start()
                app.run()
            with self.subTest(after=after):
                self.assertIn(f"**暫停的條件（{LOADING}，不是放寬）**",
                              [m.value for m in app.markdown])
                suspended = app.table[0].value
                checks = next(t.value for t in app.table if "符合" in t.value.columns)
                self.assertEqual(list(suspended.columns), ["條件", "尚未取得的資料"])
                self.assertTrue(all(v.startswith(f"{LOADING}，產生時尚未取得")
                                    for v in suspended["尚未取得的資料"]))
                self.assertEqual(set(checks["符合"]) & {"— 暫停（缺資料）"}, set())
                self.assertIn("— 暫停（資料載入中）", set(checks["符合"]))

    def test_a_locked_condition_while_loading_is_not_called_lacking(self) -> None:
        """T-246: it still stops the request."""
        app = AppTest.from_file(APP, default_timeout=180)
        app.session_state["w_L_S06_locked"] = True
        app.run()
        next(b for b in app.button if b.label == "產生號碼").click().run()
        self.assertIn(f"大樂透｜自動放寬模式｜{LOADING}", [e.value for e in app.error])
        said = [m.value for m in app.markdown]
        self.assertTrue(any(f"（已鎖定）：{LOADING}，產生時尚未取得歷史資料。" in m for m in said))
        self.assertTrue(any(f"[結果：{LOADING} 0 注]" in m for m in said))
        self.assertEqual([m for m in said if "目前只有 0 期" in m or "資料不足" in m], [])
        self.assertEqual([m for m in said if m.startswith("**第 ")], [])  # no ticket
        tips, = [m for m in said if m.startswith("**可以調整**")]
        self.assertIn("- 等資料載入完成後再按一次「產生號碼」。", tips)

    def test_a_gap_is_worded_by_what_is_still_to_come(self) -> None:
        """The engine's own reason for the previous draw; any other is about history."""
        for reason, what in ((NO_PREVIOUS, "上期號碼"), ("", "歷史資料")):
            self.assertEqual(results._awaited(reason), f"{LOADING}，產生時尚未取得{what}。")

    def test_pass_ratios_while_loading_list_what_is_still_to_come(self) -> None:
        app = AppTest.from_file(APP, default_timeout=180)
        app.session_state["w_layer"] = "advanced"
        app.session_state["w_game"] = "P"  # the smaller pool keeps the test quick
        app.run()
        next(b for b in app.button if b.label == "計算通過比例").click().run()
        self.said(app)
        suspended, = [t.value for t in app.table if "尚未取得的資料" in t.value.columns]
        said = {name.split()[0]: why for name, why in
                zip(suspended["條件"], suspended["尚未取得的資料"])}
        history = f"{LOADING}，產生時尚未取得歷史資料。"
        self.assertEqual(said, {"S06": history, "S07": history, "S13": history,
                                "S14": f"{LOADING}，產生時尚未取得上期號碼。"})

    def test_a_locked_pass_ratio_while_loading_is_not_called_lacking(self) -> None:
        app = AppTest.from_file(APP, default_timeout=180)
        app.session_state["w_layer"] = "advanced"
        app.session_state["w_L_S06_locked"] = True
        app.run()
        next(b for b in app.button if b.label == "計算通過比例").click().run()
        self.said(app)
        self.assertIn(f"通過比例｜{LOADING}\n- 鎖定的條件需要的資料尚未取得，載入完成後再計算一次。",
                      [e.value for e in app.error])

    def test_omissions_under_a_result(self) -> None:
        app = AppTest.from_file(APP, default_timeout=180).run()
        next(b for b in app.button if b.label == "產生號碼").click().run()
        box = next(e for e in app.expander if e.label.startswith("逐注尾數與遺漏"))
        self.assertEqual([i.value for i in box.info], [f"{LOADING}。不顯示遺漏。"])
        self.assertEqual([w.value for w in box.warning], [])

    def test_the_pages_that_need_data(self) -> None:
        with mock.patch.dict(os.environ, {pages.RESEARCH_FLAG: "1"}):
            for page in ("歷史統計", "策略回測", "資料健康", pages.RESEARCH_PAGE):
                with self.subTest(page=page):
                    app = AppTest.from_file(APP, default_timeout=180)
                    app.session_state["w_page"] = page
                    self.said(app.run())
                    self.assertIn(LOADING_NOTICE, [i.value for i in app.info])

    def test_history_prize_check_and_bought_tickets(self) -> None:
        app = AppTest.from_file(APP, default_timeout=180)
        app.session_state["w_page"] = "我的購號"
        app.session_state["w_show_prize"] = True
        app.session_state["w_prize_mode"] = "batch"
        self.said(app.run())
        self.assertIn(LOADING_NOTICE, [i.value for i in app.info])
        app = AppTest.from_function(bought_game, default_timeout=180).run()
        self.said(app)
        self.assertEqual([i.value for i in app.info], [LOADING_NOTICE])

    def test_next_draw_sets(self) -> None:
        why = next_exclusion.unavailable(local_data.current("L"), None, None)
        self.assertEqual(why, f"{LOADING}。")


class SilentBrowserTest(unittest.TestCase):
    """T-246: a component whose script never runs sends nothing, as here. Only the settings
    check and the server's own reasons are stood in for, and the wait is shortened to nothing:
    no token, key, bundle or draw."""

    def setUp(self) -> None:
        for patch in (mock.patch.object(remote, "configured", lambda: True),
                      mock.patch.object(remote, "_settings", lambda: SimpleNamespace(repo=""))):
            patch.start()
            self.addCleanup(patch.stop)

    def test_after_a_bounded_wait_the_pages_say_what_to_check(self) -> None:
        app = AppTest.from_file(APP, default_timeout=180).run()
        self.assertIn(LOADING_NOTICE, " ".join(i.value for i in app.info))
        with mock.patch.object(remote, "ANSWER_SECONDS", 0):
            app.run()
        self.assertEqual([e.value for e in app.exception], [])
        self.assertTrue(any(remote.SILENT in w.value for w in app.warning))
        self.assertNotIn(LOADING, " ".join(i.value for i in app.info))
        self.assertIn(str(remote.ANSWER_SECONDS), remote.SILENT)

    def test_a_timer_is_mounted_only_while_waiting(self) -> None:
        """Without it nothing runs the script again when the browser stays silent."""
        timers: list[float] = []
        enqueue = ScriptRunContext.enqueue

        def seen(context, message) -> None:
            if message.WhichOneof("type") == "auto_rerun":
                timers.append(message.auto_rerun.interval)
            enqueue(context, message)

        with mock.patch.object(ScriptRunContext, "enqueue", seen):
            app = AppTest.from_file(APP, default_timeout=180).run()
            self.assertEqual(len(timers), 1)
            self.assertLessEqual(timers[0], remote.ANSWER_SECONDS)
            timers.clear()
            with mock.patch.object(remote, "ANSWER_SECONDS", 0):
                app.run()
            self.assertEqual(timers, [])

    def test_the_timer_asks_for_the_whole_page_once_the_wait_is_over(self) -> None:
        for why, asked in ((remote.WAITING, []), (remote.SILENT, [mock.call()])):
            with self.subTest(why=why), mock.patch.object(remote.st, "rerun") as rerun, \
                    mock.patch.object(remote, "current", lambda why=why: (None, 0, why)):
                remote._watch.__wrapped__()  # what each tick of the fragment runs
                self.assertEqual(rerun.call_args_list, asked)  # no scope: a full rerun


class ServerSourceTest(unittest.TestCase):
    def test_the_server_module_keeps_nothing(self) -> None:
        """Static only: nothing that caches, writes or logs is named in remote.py."""
        source = Path(remote.__file__).read_text("utf-8")
        for word in ("cache_data", "cache_resource", "write_", "open(", "logging", "print("):
            self.assertNotIn(word, source.replace("bundle.open_plain(", ""))


class HeldSourceTest(unittest.TestCase):
    """STATIC: running these branches needs a held bundle or a session state that stands in
    for what receive() leaves, neither of which is built (D-089)."""

    def test_a_rejection_ends_the_wait(self) -> None:
        """So that a later wait is measured from its own start."""
        tree = ast.parse(Path(remote.__file__).read_text("utf-8"))
        current = next(n for n in tree.body
                       if isinstance(n, ast.FunctionDef) and n.name == "current")
        self.assertIn("if why not in (WAITING, EXPIRED):\n            state.pop(_SINCE, None)",
                      ast.unparse(current))

    def test_a_held_bundle_ends_the_wait(self) -> None:
        tree = ast.parse(Path(remote.__file__).read_text("utf-8"))
        current = next(n for n in tree.body
                       if isinstance(n, ast.FunctionDef) and n.name == "current")
        before, last = map(ast.unparse, current.body[-2:])
        self.assertEqual(before, "state.pop(_SINCE, None)")
        self.assertTrue(last.startswith("return (held.bundle,"), last)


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


class StorageFactsTest(unittest.TestCase):
    """T-35, static: a browser runs none of this here."""

    SOURCE = ScriptTest.SOURCE

    def test_write_read_back_persistence_and_mark_have_a_line_each(self) -> None:
        for name, label in (("wrote", "寫入"), ("readback", "讀回"), ("persisted", "持久儲存"),
                            ("mark", "登出標記")):
            self.assertIn(f'id="{name}" role="status"></p>', remote._HTML)
            self.assertIn(f'write("#{name}", ', self.SOURCE)
            self.assertIn(f"`{label}：${{", self.SOURCE)

    def test_a_refused_or_unknown_persistence_is_no_failed_save(self) -> None:
        save = self.SOURCE[self.SOURCE.index("async function save()"):
                           self.SOURCE.index("async function logout()")]
        after = save[save.index('kv.delete("out");'):save.index("} catch (error) {\n    const code")]
        self.assertIn('persistence("persist").then(', after)
        self.assertNotIn("await persistence", after)
        self.assertNotIn("未保存", after)
        self.assertIn('kv.getKey("auth")', after)  # the read back loads no stored value
        words = self.SOURCE[self.SOURCE.index("const PERSIST"):self.SOURCE.index("const others")]
        for answer in ("true: ", "false: ", "null: "):
            self.assertIn(answer, words)
        self.assertNotIn("保存失敗", words)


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

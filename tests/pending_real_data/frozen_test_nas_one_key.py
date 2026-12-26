"""owner_pc.py run and its report (D-083), against a pretended NAS and a pretended GitHub.

The remote command really runs here, in sh, up to sudo; sudo is a stand-in that takes the
password as sudo -S does. Windows, DSM and GitHub themselves are not verified. Names,
tokens, addresses and draws are made up.
"""
from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy" / "nas"))

import install  # noqa: E402
import nas_run  # noqa: E402
import owner_pc  # noqa: E402
import owner_report  # noqa: E402
from test_data_bundle import KEY, L_NAME, P_NAME, made_up_csv  # noqa: E402

from lotto_studio.data import bundle, fetch  # noqa: E402
from lotto_studio.data.store import now_utc  # noqa: E402

SHA, OLD = "a" * 40, "b" * 40
FAKE = {L_NAME: made_up_csv("L"), P_NAME: made_up_csv("P")}
PASSWORD, READ = "made-up pass" + "word", "github_pat_" + "r" * 30
LOGIN, PORT, REPO = "made-up-user@made-up-host", "2299", "made-up-owner/made-up-data"
KEY_TEXT = base64.b64encode(KEY).decode()
SECRETS = (PASSWORD, READ, KEY_TEXT, "made-up", PORT, "192.0.2.7", "/volume1", "container-x",
           "7 11 13 17 19 23", "C:\\")

FAKE_SSH = """#!{python} -I
import os, subprocess, sys
root, remote = {root!r}, sys.argv[-1]
open(os.path.join(root, "calls"), "a").write(" ".join(sys.argv[1:-1]) + chr(10))
if os.path.exists(os.path.join(root, "refused")):
    sys.exit(255)
remote = remote.replace("/volume1/LOTTO_STUDIO", os.path.join(root, "nas"))
if os.path.exists(os.path.join(root, "damaged")):
    sent = sys.stdin.buffer.read()
    sys.exit(subprocess.run(["sh", "-c", remote], input=b"x" + sent[1:]).returncode)
sys.exit(subprocess.run(["sh", "-c", remote]).returncode)
"""
# sudo -k -S -p '' PROGRAM...: one line of standard input, byte by byte
FAKE_SUDO = """#!{python} -I
import json, os, sys
root, line = {root!r}, b""
open(os.path.join(root, "sudo"), "a").write(" ".join(sys.argv[1:]) + chr(10))
if "publish-on" in sys.argv:
    sys.exit(0)
while not line.endswith(b"\\n"):
    line += os.read(0, 1) or sys.exit(1)
if line != {password!r}.encode() + b"\\n":
    print("Sorry, try again. made-up-user"); sys.exit(1)
assert os.read(0, 1) == b"", "the password was not the last thing sent"
answers = sorted(n for n in os.listdir(root) if n.startswith("answer"))
name = os.path.join(root, answers[0])
answer = json.load(open(name))
if len(answers) > 1:
    os.unlink(name)
print("made-up-host 192.0.2.7 /volume1 container-x")  # shown to the Owner only
if answer["facts"] is not None:
    print("LS-RESULT " + json.dumps(answer["facts"]))
sys.exit(answer["code"])
"""


@unittest.skipIf(os.name == "nt", "the stand-ins for ssh and sudo are scripts")
class RunTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.work, self.kept = self.root / "pc", self.root / "kept"
        for folder in (self.work, self.kept, self.root / "bin", self.root / "nas"):
            folder.mkdir()
        for name, text in (("ssh", FAKE_SSH), ("sudo", FAKE_SUDO)):
            file = self.root / "bin" / name
            file.write_text(text.format(python=sys.executable, root=str(self.root),
                                        password=PASSWORD), "utf-8")
            file.chmod(0o755)
        (self.work / "owner.json").write_text(
            json.dumps({"ssh": LOGIN, "port": PORT, "repo": REPO}), "utf-8")
        (self.kept / "backup_log.jsonl").write_text(json.dumps(
            {"at": "2000-01-01T04:00:20Z", "ok": False, "error": f"{LOGIN} C:\\x"}) + "\n", "utf-8")
        self.hashes = {name[-5]: owner_pc.hashlib.sha256(data).hexdigest()
                       for name, data in FAKE.items()}
        self.blob = bundle.pack(FAKE, SHA, KEY)
        self.private, self.files = True, ["README.md", "draws.lsbundle"]
        self.opened: list[str] = []
        self.shell: list[str] = []
        self.off = False
        self.answer()
        for patch in (
                mock.patch.dict(os.environ, PATH=f"{self.root / 'bin'}{os.pathsep}{os.environ['PATH']}"),
                mock.patch.object(owner_pc, "github", self.github),
                mock.patch.object(owner_pc, "hands_off", lambda now: self.off),
                mock.patch.object(owner_pc, "powershell", self.powershell),
                mock.patch.object(owner_pc, "restore_python", lambda *a: Path(sys.executable)),
                mock.patch.object(owner_pc.time, "sleep", lambda s: None),
                mock.patch.object(owner_pc.webbrowser, "open",
                                  lambda url: self.opened.append(url) or True)):
            patch.start()
            self.addCleanup(patch.stop)

    def powershell(self, command: str) -> str:
        self.shell.append(command)
        return "2000-01-01T12:00:01 0" if "Task" in command else ""

    def github(self, token: str, path: str, *args: object, **kwargs: object) -> tuple:
        path = path.split("?")[0].removeprefix(f"/repos/{REPO}")
        if token != READ:
            return 401, {}, b""
        data = {"": json.dumps({"private": self.private}).encode(),
                "/contents/draws.lsbundle": self.blob,
                "/contents/": json.dumps([{"name": n} for n in self.files]).encode()}[path]
        return 200, {}, data

    def facts(self, **changes: object) -> dict:
        steps = {"check": "ok", "upgrade": "ok", "publish": "ok", "collect": "ok"}
        return {"steps": steps, "old": OLD, "now": SHA, "problems": ["stale_L"],
                "games": {g: {"rows": 2, "date": "2000-01-03", "sha256": h}
                          for g, h in self.hashes.items()},
                "updates": [["2000-01-01T16:30:05Z", "failed", "data.gov.tw", 503]],
                "daily": ["2000-01-01T17:45:05Z", "ok", None],
                "held": {"L": [1, "2000-01-03", "2000-01-01T17:45:05Z"], "P": None},
                "monitor": ["2000-01-01T08:00:01", 1], "watch": ["same", 1], **changes}

    def answer(self, facts: object = "good", code: int = 0, name: str = "answer") -> None:
        (self.root / name).write_text(json.dumps(
            {"facts": self.facts() if facts == "good" else facts, "code": code}), "utf-8")

    def call(self, *extra: str, code: int = 0, typed: tuple[str, ...] = (PASSWORD, READ, KEY_TEXT),
             lines: tuple[str, ...] = ()) -> tuple[str, str]:
        """(shown, report). No secret is shown, and the report holds nothing of this place."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), \
                mock.patch.object(owner_pc.getpass, "getpass", side_effect=typed) as asked, \
                mock.patch("builtins.input", side_effect=lines):
            got = owner_pc.main(["run", "--sha", SHA, "--digest", nas_run.code_digest(ROOT),
                                 "--work", str(self.work), "--kept", str(self.kept), *extra])
        self.asked = asked.call_count
        shown = out.getvalue()
        self.assertEqual(got, code, shown)
        for secret in (PASSWORD, READ, KEY_TEXT):
            self.assertNotIn(secret, shown)
            for file in self.work.rglob("*"):
                self.assertFalse(file.is_file() and secret.encode() in file.read_bytes(), file)
        self.assertFalse([p for p in self.work.iterdir() if p.name.startswith(("send-", "restored-"))])
        reports = sorted(self.work.glob("report-*.txt"))
        text = reports[-1].read_text("utf-8") if reports else ""
        for word in (*SECRETS, str(self.root)):
            self.assertNotIn(word, text)
            self.assertNotIn(word, "".join(urllib.parse.unquote_plus(u) for u in self.opened))
        for file in reports:
            file.unlink()
        return shown, text

    def sudo_calls(self) -> int:
        file = self.root / "sudo"
        return len(file.read_text().splitlines()) if file.exists() else 0

    def test_everything_goes_well(self) -> None:
        shown, text = self.call("--drill")
        self.assertIn("結果 OK 0", text)
        self.assertIn("步驟 前置=通過 傳送=通過 升級=通過 發布=通過 收集=通過 取回=通過 比對=通過", text)
        self.assertIn(f"L 2 2000-01-03 {self.hashes['L']}", text)
        self.assertIn("更新 2000-01-01T16:30:05Z failed data.gov.tw 503\n每日 2000-01-01T17:45:05Z ok "
                      "L 1 2000-01-03 2000-01-01T17:45:05Z P -\n", text)
        self.assertIn("監看 2000-01-01T08:00:01 1\n監看指令=相符 監看重跑=1\n備份工作 2000-01-01T12:00:01 0\n"
                      "備份 2000-01-01T04:00:20Z failed", text)
        self.assertEqual(self.asked, 3)
        calls = (self.root / "calls").read_text().splitlines()
        self.assertEqual(len(calls), 1)  # one connection: one login password
        self.assertTrue(calls[0].startswith("-T -p 2299 "))
        self.assertTrue((self.root / "sudo").read_text().rstrip().endswith(
            f"install.py auto {nas_run.code_digest(ROOT)} drill"))
        incoming = self.root / "nas" / "incoming"
        self.assertEqual(nas_run.code_digest(incoming / "code"), nas_run.code_digest(ROOT))
        self.assertEqual(json.loads((incoming / "handover.json").read_text())["sha"], SHA)
        self.assertEqual(len(self.opened), 1)
        page = urllib.parse.urlsplit(self.opened[0])
        self.assertEqual((page.netloc, page.path), ("github.com", "/Wen-2027/LOTTO_STUDIO/issues/new"))
        self.assertEqual(urllib.parse.parse_qs(page.query)["body"], [text])
        self.assertLessEqual(len(self.opened[0]), owner_report.MAX_URL)
        self.assertTrue([c for c in self.shell if "Set-Clipboard" in c])
        self.assertIn("不會自動送出", shown)

    def test_pasting_again_skips_what_is_done(self) -> None:
        self.call()
        facts = self.facts()
        facts["steps"].update(upgrade="skip", publish="skip")
        self.answer(facts)
        _, text = self.call(typed=(PASSWORD,))  # neither token nor key is asked for
        self.assertIn("升級=略過 發布=略過 收集=通過 取回=略過 比對=略過", text)
        names = sorted(p.name for p in (self.root / "nas").iterdir())
        self.assertEqual(names, ["incoming"])  # the same version is not put aside
        # new data since: compared again, so asked for now
        for game in facts["games"].values():
            game["sha256"] = "0" * 64
        self.answer(facts)
        _, text = self.call(code=1)
        self.assertIn("取回=通過 比對=失敗", text)

    def test_reserved_hours_start_nothing(self) -> None:
        self.off = True
        shown, text = self.call(code=1, typed=())
        self.assertIn("保留時段", shown)
        self.assertEqual((text, self.opened, self.asked), ("", [], 0))
        self.assertFalse((self.root / "calls").exists())

    def test_each_failure_before_the_nas_stops_there(self) -> None:
        def stopped(**kwargs: object) -> None:
            _, text = self.call(code=1, **kwargs)
            self.assertIn("結果 STOP 1", text)
            self.assertIn("步驟 前置=失敗\n", text)
            self.assertFalse((self.root / "calls").exists())

        stopped(typed=("",))
        stopped(typed=(PASSWORD, "x y", KEY_TEXT))
        stopped(typed=(PASSWORD, READ, "short"))
        stopped(typed=(PASSWORD, READ + "x", KEY_TEXT))  # GitHub does not know it
        self.private = False
        stopped()
        self.private = True
        with mock.patch.object(owner_pc, "restore_python", side_effect=OSError("C:\\x")):
            stopped()
        with mock.patch.object(owner_pc, "code_digest", lambda root: "0" * 64):
            stopped(typed=())

    def test_not_let_in_or_damaged_on_the_way(self) -> None:
        (self.root / "refused").touch()
        _, text = self.call(code=1)
        self.assertIn("步驟 前置=通過 傳送=失敗\n", text)
        (self.root / "refused").unlink()
        (self.root / "nas" / "incoming").mkdir()
        (self.root / "damaged").touch()
        _, text = self.call(code=1)
        self.assertIn("傳送=失敗\n", text)
        self.assertEqual(list((self.root / "nas" / "incoming").iterdir()), [])  # untouched
        self.assertEqual(self.sudo_calls(), 0)

    def test_wrong_sudo_password_or_lost_connection(self) -> None:
        _, text = self.call(code=1, typed=("wrong", READ, KEY_TEXT))
        self.assertIn("傳送=通過 升級=?\n", text)
        self.answer(None, 255)
        _, text = self.call(code=1)
        self.assertIn("結果 STOP 255", text)

    def test_failures_on_the_nas_end_it(self) -> None:
        for steps, extra, wanted in (
                ({"check": "fail"}, {}, "前置=失敗"),
                ({"check": "ok", "upgrade": "fail", "rollback": "ok"}, {"now": OLD}, "升級=失敗 回復=通過"),
                ({"check": "ok", "upgrade": "fail", "rollback": "fail"}, {"service": "stopped"},
                 "升級=失敗 回復=失敗\n服務 stopped"),
                ({"check": "ok", "upgrade": "ok", "publish": "fail"}, {}, "發布=失敗")):
            with self.subTest(wanted=wanted):
                self.answer(self.facts(steps=steps, **extra), 1)
                _, text = self.call(code=1)
                self.assertIn(wanted, text)
                self.assertNotIn("取回", text)  # nothing after it
                self.assertIn("結果 STOP 1", text)

    def test_failures_after_the_nas(self) -> None:
        good = self.blob
        self.files.append("made-up.csv")
        self.assertIn("取回=失敗\n", self.call(code=1)[1])
        self.files.pop()
        for blob, wanted in ((b"", "取回=失敗\n"), (good[:-1], "比對=失敗\n"),
                             (bundle.pack(FAKE, SHA, bytes(32)), "比對=失敗\n")):
            self.blob = blob
            self.assertIn(wanted, self.call(code=1)[1])
        self.assertFalse((self.work / "compared.json").exists())

    def test_publishing_off_and_switched_on(self) -> None:
        off = self.facts()
        off["steps"]["publish"] = "off"
        self.answer(off)
        _, text = self.call(typed=(PASSWORD, ""))
        self.assertIn("發布=未啟用 收集=通過 取回=未啟用 比對=未啟用", text)
        again = self.facts(old=SHA)
        again["steps"]["upgrade"] = "skip"
        self.answer(off, name="answer")
        self.answer(again, name="answer2")
        _, text = self.call("--publish-on")
        self.assertIn("升級=通過 發布=通過 收集=通過 取回=通過 比對=通過", text)
        self.assertIn(f"原版 {OLD}", text)
        self.assertIn("-t -p 2299", (self.root / "calls").read_text())

    def test_first_use_asks_for_the_address_once(self) -> None:
        (self.work / "owner.json").unlink()
        (self.root / "refused").touch()
        self.call(code=1, lines=(LOGIN, PORT, REPO))
        self.assertFalse((self.work / "owner.json").exists())  # not proven: asked again
        (self.root / "refused").unlink()
        self.call(code=1, lines=("x", PORT, REPO), typed=())
        self.call(code=1, lines=(LOGIN, PORT, "Wen-2027/LOTTO_STUDIO"), typed=())
        self.call(lines=(LOGIN, PORT, REPO))
        self.call()


class ReportTest(unittest.TestCase):
    FIELDS = ("result", "code", "at", "target", "old", "now", "steps", "service", "others", "games",
              "problems", "updates", "daily", "held", "monitor", "watch", "task",
              "backups")
    PLANTED = (PASSWORD, READ, KEY_TEXT, REPO, LOGIN, "192.0.2.7", "192.0.2.7:2299", "/volume1/x",
               "C:\\Users\\made-up", "container-x", "07,11,13,17,19,23,29", "07 11 13 17 19 23",
               "2000-01-01T00:00:00Z container-x", "OK container-x", "stale_L container-x",
               "a" * 39 + "\n", "a" * 40 + "\n", "0" * 64 + "x", -1, 3.5, True, None, 1 << 40,
               [[1, 2, 3]], {"x": "container-x"})

    def full(self) -> dict:
        at = now_utc()
        return {"result": "OK", "code": 4294967295, "at": at, "target": SHA, "old": OLD, "now": SHA,
                "steps": {step: "off" if step in ("publish", "fetch", "compare") else "fail"
                          for step in owner_report.STEPS}, "service": "unknown",
                "others": [999, 999, 999],
                "games": {g: {"rows": 99999, "date": "2000-01-03", "sha256": "0" * 64} for g in "LP"},
                "problems": ["last_run_wait_requested", "publish_failed", "stale_L", "stale_P",
                             "daily_skipped_L_unreadable", "daily_skipped_P_unreadable",
                             "daily_not_updated"],
                "updates": [[at, "wait_requested", "cdn.taiwanlottery.com.tw", 503]] * 9,
                "daily": [at, "not_updated", 503],
                "held": {g: [99999, "2000-01-03", at] for g in "LP"}, "monitor": ["2000-01-01T08:00:01", 255], "watch": ["unread", "fail"],
                "task": ["2000-01-01T08:00:01", 4294967295], "backups": [[at, "failed"]] * 9}

    def test_the_longest_report_fits_into_the_address(self) -> None:
        facts = self.full()
        del facts["service"], facts["steps"]["rollback"]  # after going back nothing is collected
        text = owner_report.text(facts)
        link, whole = owner_report.address(text, self.full()["at"])
        self.assertTrue(whole)
        self.assertLessEqual(len(link), owner_report.MAX_URL)
        self.assertNotIn("?", text)
        link, whole = owner_report.address(text * 3, self.full()["at"])
        self.assertFalse(whole)
        self.assertLessEqual(len(link), owner_report.MAX_URL)
        self.assertIn("剪貼簿", urllib.parse.unquote_plus(link))

    def test_why_the_task_of_dsm_was_not_read(self) -> None:
        def told(monitor: object, watch: object) -> str:
            return owner_report.text({"monitor": monitor, "watch": watch}).partition("監看 ")[2]

        for name in install.NO_TASK:
            self.assertEqual(told(name, ["unread", "fail"]), f"{name}\n監看指令=讀不到 監看重跑=失敗\n")
        self.assertEqual(told(["bad_format"] * 2, ["other", 0]), "bad_format bad_format\n監看指令=不符 監看重跑=0\n")
        self.assertEqual(told(["2000-01-01T08:00:01", "bad_format"], None),
                         "2000-01-01T08:00:01 bad_format\n監看指令=? 監看重跑=?\n")
        self.assertEqual(told("container-x", ["container-x", "container-x"]), "?\n監看指令=? 監看重跑=?\n")

    def test_every_problem_of_the_daily_page_has_a_name(self) -> None:
        source = (ROOT / "src/lotto_studio/data/daily.py").read_text("utf-8")
        ends = set(re.findall(r'(?:log\(data_dir, |status = |return )"([a-z_]+)"', source))
        ends |= set(re.findall(r'else "([a-z_]+)"', source)) - {"ok"}
        ends = {end for end in ends if end not in ("ok", "resumed", "idle")}
        self.assertLessEqual({"stopped", "failed", "not_updated", "started", "unreadable"}, ends)
        codes = [f"daily_{end}" for end in ends] + [
            f"daily_skipped_{g}_{why}" for g in "LP" for why in bundle.SKIPPED] + [
            f"daily_mismatch_{g}" for g in "LP"]
        self.assertEqual([c for c in codes if c not in owner_report.PROBLEMS], [])
        self.assertLessEqual(ends - {"unreadable"}, set(owner_report.DAILY))  # log entries
        self.assertEqual(set(owner_report.SITES), set(install.SITES))
        self.assertEqual(set(owner_report.SITES), fetch.ALLOWED_HOSTS)

    def test_nothing_planted_comes_out(self) -> None:
        allowed = set(re.findall(r"\S+", owner_report.text(self.full()))) | {"?", "-"}
        known = dict(word.split("=") for word in allowed if "=" in word)

        def clean(facts: dict) -> None:
            text = owner_report.text(facts)
            for word in re.findall(r"\S+", text):
                name, _, value = word.partition("=")
                if value in ("?", *owner_report.RESULTS.values()):
                    word = f"{name}={known[name]}"
                self.assertIn(word, allowed)

        def places(value: object, path: tuple = ()) -> list[tuple]:
            inner = value.items() if isinstance(value, dict) else \
                enumerate(value) if isinstance(value, list) else ()
            return [path, *(p for k, v in inner for p in places(v, (*path, k)))]

        self.assertEqual(set(self.full()), set(self.FIELDS))
        for path in places(self.full())[1:]:
            for planted in self.PLANTED:
                with self.subTest(path=path, planted=planted):
                    facts = self.full()
                    allowed |= {facts["at"]}
                    target = facts
                    for key in path[:-1]:
                        target = target[key]
                    target[path[-1]] = planted
                    clean(facts)
        facts = self.full()
        for name in ("password", "container-x", REPO):  # fields the report does not know
            facts[name] = facts["steps"][name] = facts["games"][name] = name
        clean(facts)

    def test_values_are_written_anew(self) -> None:
        self.assertEqual(owner_report.moment("2000-1-2T3:4:5Z"), "2000-01-02T03:04:05Z")
        self.assertEqual(owner_report.moment("２０００-01-02T03:04:05Z"), "?")
        self.assertEqual(owner_report.text({}).splitlines()[0], "結果 ? ?")

    def test_the_clock_of_the_run(self) -> None:
        with mock.patch.object(owner_pc, "datetime", mock.Mock(now=lambda zone: datetime(
                2000, 1, 1, 11, 20, tzinfo=timezone.utc))):  # 19:20 in Taipei
            with self.assertRaisesRegex(owner_pc.Stop, "保留時段"):
                owner_pc.run(SHA, "0" * 64, Path("/nowhere"), "/volume1/x", False, False, Path("x"))


if __name__ == "__main__":
    unittest.main()

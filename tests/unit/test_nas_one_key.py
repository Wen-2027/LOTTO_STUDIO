"""One-key run without a pretended NAS, SSH, sudo or GitHub (D-089).

What runs: the real tool where it stops before the NAS (the report is the one it writes), the
part of its remote command before sudo in this machine's real sh with the tar it really
builds (whole and with one byte changed), and the report's functions on real values of this
machine. Nothing after sudo, no login and no comparison is run.
"""
from __future__ import annotations

import contextlib
import getpass
import hashlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "deploy" / "nas"))

import install  # noqa: E402
import nas_run  # noqa: E402
import owner_pc  # noqa: E402
import owner_report  # noqa: E402

from lotto_studio.data import bundle, fetch, update  # noqa: E402
from lotto_studio.data.store import now_utc  # noqa: E402

REPORT_SOURCE = (ROOT / "deploy" / "nas" / "owner_report.py").read_text("utf-8")


def head_commit() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout.strip()


@unittest.skipIf(os.name == "nt", "sh and tar of the NAS; getpass of Windows reads the console")
class RunTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name)
        self.work, self.kept = self.top / "work", self.top / "kept"
        self.work.mkdir()
        self.kept.mkdir()
        self.digest = nas_run.code_digest(ROOT)

    def run_tool(self, digest: str, typed: str = "") -> tuple[subprocess.CompletedProcess, str]:
        """(process, report). In the reserved hours of the real clock there is no report."""
        before = datetime.now(timezone.utc)
        done = subprocess.run(
            [sys.executable, "-I", "-B", str(ROOT / "deploy" / "nas" / "owner_pc.py"), "run",
             "--sha", head_commit(), "--digest", digest, "--work", str(self.work),
             "--kept", str(self.kept)], input=typed, capture_output=True, encoding="utf-8",
            env={**os.environ, "BROWSER": "true", "PYTHONIOENCODING": "utf-8"},
            start_new_session=True, timeout=120)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        reports = sorted(self.work.glob("report-*.txt"))
        if "保留時段" in done.stderr:
            after = datetime.now(timezone.utc)
            self.assertTrue(nas_run.hands_off(before) or nas_run.hands_off(after))
            self.assertEqual(reports, [])
            return done, ""
        text = reports[-1].read_text("utf-8")
        for report in reports:
            report.unlink()
        self.assertFalse((self.work / "owner.json").exists())
        self.assertNotIn(str(self.top), text)
        return done, text

    def test_reserved_hours_start_nothing(self) -> None:
        """Real clock: inside the hours nothing starts. Static: it is asked first. The other
        branch of the day is only read, not run."""
        self.run_tool(self.digest[::-1])
        source = (ROOT / "deploy" / "nas" / "owner_pc.py").read_text("utf-8")
        self.assertRegex(source, r"kept: Path\) -> int:\n    if hands_off\(datetime\.now\(timezone\.utc\)\):"
                                 r"\n        raise Stop\(")

    def test_each_failure_before_the_nas_stops_there(self) -> None:
        """A digest that is not this code's, then nothing typed."""
        for digest, told in ((self.digest[::-1], "稽核版本不符"), (self.digest, "格式不符")):
            done, text = self.run_tool(digest, "\n\n\n")
            if text:
                self.assertIn(told, done.stderr)
                self.assertIn("結果 STOP 1", text)
                self.assertIn("步驟 前置=失敗\n", text)

    def test_first_use_asks_for_the_address_once(self) -> None:
        """Only the refusals: the public repository as data store is not accepted or kept."""
        login = f"{getpass.getuser()}@localhost"
        done, text = self.run_tool(self.digest, f"{login}\n22\n{owner_pc.CODE_REPO}\n")
        if text:
            self.assertIn("私人庫不可填公開程式庫", done.stderr)
            self.assertNotIn(login, text)

    def handed(self) -> owner_pc.Run:
        """What the tool itself would send: start() stops at the first question."""
        it = owner_pc.Run(head_commit(), self.digest, self.work, str(self.top / "share"), False)
        with open(os.devnull, encoding="utf-8") as closed, mock.patch.object(sys, "stdin", closed), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(owner_pc.Stop):
            it.start()
        return it

    def send(self, it: owner_pc.Run, tar: bytes, rest: bytes) -> subprocess.CompletedProcess:
        """The remote command up to sudo, with `cat` showing what would be left for sudo."""
        head, after = owner_pc.REMOTE.split(" && sudo ")
        self.assertIn("install.py auto {digest}", after)
        remote = (head + " && cat; }} 2>&1").format(
            share=it.share, receive=owner_pc.RECEIVE, size=len(it.tar), digest=it.digest,
            tar=hashlib.sha256(it.tar).hexdigest(), listed=it.listed)
        return subprocess.run(["sh", "-c", remote], input=tar + rest, capture_output=True,
                              timeout=120)

    def test_everything_goes_well(self) -> None:
        """Only the transfer: unpacked, checked, and the rest of the connection left over."""
        it = self.handed()
        share = Path(it.share)
        share.mkdir()
        rest = os.urandom(16).hex().encode() + b"\n"
        for _ in range(2):  # the same version again is not put aside
            done = self.send(it, it.tar, rest)
            self.assertEqual(done.stdout, b"LS-SENT\n" + rest, done.stdout)
            self.assertEqual(done.returncode, 0)
            self.assertEqual([p.name for p in share.iterdir()], ["incoming"])
            self.assertEqual(nas_run.code_digest(share / "incoming" / "code"), self.digest)
        changed = share / "incoming" / "code" / "deploy" / "nas" / "nas_run.py"
        old = changed.read_bytes() + b"#\n"
        changed.write_bytes(old)
        self.assertEqual(self.send(it, it.tar, rest).returncode, 0)
        aside, = share.glob("incoming-old.*")
        self.assertEqual((aside / "code" / "deploy" / "nas" / "nas_run.py").read_bytes(), old)
        self.assertEqual(nas_run.code_digest(share / "incoming" / "code"), self.digest)

    def test_not_let_in_or_damaged_on_the_way(self) -> None:
        """Only the damaged half: one changed byte and nothing of the version in place moves."""
        it = self.handed()
        share = Path(it.share)
        (share / "incoming").mkdir(parents=True)
        damaged = it.tar[:-1] + bytes([it.tar[-1] ^ 1])
        done = self.send(it, damaged, b"")
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn(b"LS-SENT", done.stdout)
        self.assertEqual(list((share / "incoming").iterdir()), [])


class ReportTest(unittest.TestCase):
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

    def test_the_new_year_problems_of_status_are_written_in_the_report(self) -> None:
        """T-209: the codes `status` makes from update.NEW_YEAR_PROBLEMS, and every word the
        update run can set (read from its source), have a name in the report."""
        source = (ROOT / "src/lotto_studio/data/update.py").read_text("utf-8")
        self.assertEqual(set(re.findall(r'\bproblem = "([a-z_]+)"', source)),
                         set(update.NEW_YEAR_PROBLEMS))
        codes = [f"new_year_{word}" for word in update.NEW_YEAR_PROBLEMS]
        self.assertEqual(codes, ["new_year_failed", "new_year_unlisted"])
        self.assertIn("問題 new_year_failed new_year_unlisted\n",
                      owner_report.text({"problems": codes}))

    def test_the_longest_report_fits_into_the_address(self) -> None:
        """Only the fallback: a text too long for an address is left to the clipboard. The
        length of a full report is not measured."""
        short = owner_report.text({})
        link, whole = owner_report.address(short, now_utc())
        self.assertTrue(whole)
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(link).query)["body"], [short])
        link, whole = owner_report.address(short * owner_report.MAX_URL, now_utc())
        self.assertFalse(whole)
        self.assertLessEqual(len(link), owner_report.MAX_URL)
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(link).query)["body"],
                         [owner_report.PASTE])

    @unittest.skipIf(Path(install.SCHEDULER).exists(), "this is a DSM machine")
    def test_why_the_task_of_dsm_was_not_read(self) -> None:
        """What the real task() and watched() say on a machine without DSM, and the two
        words install.py has for a task that is not read."""
        with tempfile.TemporaryDirectory() as tmp:
            nas = install.Nas(Path(tmp), ROOT)
            task = nas.task()
            facts = {"monitor": task, "watch": nas.watched(task)}
        self.assertEqual(owner_report.text(facts).partition("監看 ")[2],
                         "no_answer\n監看指令=讀不到 監看重跑=失敗\n")
        self.assertEqual(owner_report.NO_TASK, install.NO_TASK)
        for name in install.NO_TASK:
            self.assertIn(f"監看 {name}\n", owner_report.text({"monitor": name}))

    def test_values_are_written_anew(self) -> None:
        """The real time, also written with small letters; only the form's own comes out."""
        now = now_utc()
        self.assertEqual(owner_report.moment(now.lower()), now)
        self.assertEqual(owner_report.moment(now + " "), "?")
        self.assertEqual(owner_report.text({}).splitlines()[0], "結果 ? ?")

    def test_nothing_planted_comes_out(self) -> None:
        """A real local path in every field the report reads, and values just outside a
        field's form. Full reports with one bad value among good ones are not built."""
        fields = {a or b or c for a, b, c in re.findall(
            r"""facts\.get\(["'](\w+)["']\)|(?:part\(|facts\[)["'](\w+)["']|["'](\w+)["'] in facts""",
            REPORT_SOURCE)}
        self.assertLessEqual({"result", "steps", "games", "problems", "watch", "backups"}, fields)
        path = str(ROOT)
        shapes = [path, [path], {path: path}, {"L": {"rows": path, "date": path, "sha256": path}},
                  {"L": [path] * 3}, {name: path for name in owner_report.STEPS},
                  *([[path] * size] * size for size in (1, 2, 3, 4))]
        for name in sorted(fields):
            for shape in shapes:
                with self.subTest(field=name, shape=shape):
                    self.assertNotIn(path, owner_report.text({name: shape}))
        self.assertNotIn(path, owner_report.text({path: path}))
        head = head_commit()
        self.assertEqual(owner_report.digest(head, 40), head)
        for value in (head + "\n", head + "0", head[:-1], head.upper(), None):
            self.assertEqual(owner_report.digest(value, 40), "?", value)
        for value in (-1, 3.5, True, None, 0x100000000, path):
            self.assertEqual(owner_report.number(value), "?", value)
        for known in owner_report.PROBLEMS:
            self.assertEqual(owner_report.word(known, owner_report.PROBLEMS), known)
            self.assertEqual(owner_report.word(f"{known} {path}", owner_report.PROBLEMS), "?")


if __name__ == "__main__":
    unittest.main()

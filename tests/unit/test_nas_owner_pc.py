"""Owner's PC tool without a pretended NAS (D-089).

What runs: the real tool on real temporary folders, data files without any draw row (and
changed bytes of them), a really generated SSH key, the real sh, tar and ssh of this machine
- ssh only towards a closed port of this machine itself. Nothing answers for the NAS, so a
transfer from it, its login and its forced command stay unverified.
"""
from __future__ import annotations

import ast
import contextlib
import getpass
import hashlib
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for extra in (ROOT / "src", ROOT / "deploy" / "nas"):
    sys.path.insert(0, str(extra))

import nas_run  # noqa: E402
from nas_run import code_digest, hands_off  # noqa: E402
import owner_pc  # noqa: E402

from lotto_studio.data import draws, snapshot  # noqa: E402

TREE = ast.parse((ROOT / "deploy" / "nas" / "owner_pc.py").read_text("utf-8"))
TOOL = ROOT / "deploy" / "nas" / "owner_pc.py"
HEADER = (",".join(draws.CANONICAL) + "\n").encode()
POSIX = unittest.skipIf(os.name == "nt", "sh, tar and modes of the NAS")


def function(name: str) -> ast.FunctionDef:
    return next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == name)


def head_commit() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout.strip()


def empty_data(folder: Path, game: str = "L") -> Path:
    """The empty state: a table with its header and no row, its raw copy, an empty manifest."""
    (folder / "raw").mkdir(parents=True, exist_ok=True)
    raw = folder / "raw" / f"{hashlib.sha256(HEADER).hexdigest()}.bin"
    if not raw.exists():  # a snapshot made it read-only
        raw.write_bytes(HEADER)
    (folder / "canonical").mkdir(exist_ok=True)
    (folder / "canonical" / f"draws_{game}.csv").write_bytes(HEADER)
    (folder / "manifest.jsonl").touch()
    return folder


def call(*argv: object) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        return owner_pc.main([str(a) for a in argv]), out.getvalue()


def closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Temporary(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name)


class OwnerPcTest(Temporary):
    def setUp(self) -> None:
        super().setUp()
        self.nas = self.top / "nas"
        self.nas.mkdir()
        self.digest = nas_run.code_digest(ROOT)

    def prepare(self, *extra: object, digest: str = "") -> tuple[int, str]:
        return call("prepare", "--nas", self.nas, "--sha", head_commit(), "--digest",
                    digest or self.digest, *extra)

    def test_hand_over(self) -> None:
        pc = empty_data(self.top / "pc")
        before = {p: p.read_bytes() for p in pc.rglob("*") if p.is_file()}
        stale = self.nas / "incoming" / "code" / "src" / "old.py"
        stale.parent.mkdir(parents=True)
        stale.touch()
        code, text = self.prepare("--data", pc)
        self.assertEqual(code, 0, text)
        self.assertFalse(stale.exists())
        incoming = self.nas / "incoming"
        note = json.loads((incoming / "handover.json").read_text("utf-8"))
        self.assertEqual(nas_run.code_digest(incoming / "code"), self.digest)
        self.assertEqual(snapshot.verify(incoming / "snapshot" / note["snapshot"],
                                         note["sums_sha256"]), [])
        listed = snapshot.read_sums(incoming / "snapshot" / note["snapshot"] / "SHA256SUMS")
        self.assertIn("manifest.jsonl", listed)
        self.assertTrue([name for name in listed if name.startswith("raw/")])
        self.assertEqual({p: p.read_bytes() for p in before}, before)  # originals untouched

    def test_refusals_hand_over_nothing(self) -> None:
        for extra, digest in (((), self.digest[::-1]), (("--data", self.nas), "")):
            code, _ = self.prepare(*extra, digest=digest)
            self.assertEqual(code, 1)
            self.assertFalse((self.nas / "incoming" / "handover.json").exists())

    def test_needs_no_installed_packages(self) -> None:
        """The PC's plain Python runs it: pandas and the like must not be imported."""
        code = ("import sys;sys.path.insert(0,sys.argv[1]);import owner_pc;"
                "sys.exit(any(m in sys.modules for m in ('pandas','numpy')))")
        done = subprocess.run([sys.executable, "-c", code, str(ROOT / "deploy" / "nas")])
        self.assertEqual(done.returncode, 0)

    def test_every_question_goes_through_the_interruption_guard(self) -> None:
        """Static: input and getpass are only handed to typed(), never called by themselves."""
        calls = [node for node in ast.walk(ast.parse(TOOL.read_text("utf-8")))
                 if isinstance(node, ast.Call)]
        direct = [ast.unparse(node) for node in calls
                  if ast.unparse(node.func) in ("input", "getpass.getpass")]
        self.assertEqual(direct, [])
        guarded = [ast.unparse(node.args[0]) for node in calls
                   if ast.unparse(node.func) == "typed"]
        self.assertEqual(sorted(guarded), ["getpass.getpass"] * 4 + ["input"])


@unittest.skipIf(os.name == "nt", "Windows getpass reads the console, not the closed input")
class InterruptedInputTest(unittest.TestCase):
    """The real program, its input really at the end: no terminal and nothing to read."""

    def tool(self, *argv: str) -> subprocess.CompletedProcess:
        browser = f'"{sys.executable}" -I -c pass %s'  # nothing opens on the screen
        return subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(TOOL), *argv],
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=120,
            start_new_session=True,  # no /dev/tty for getpass to fall back on
            env={**os.environ, "BROWSER": browser})

    def test_a_hidden_question_stops_without_a_traceback(self) -> None:
        done = self.tool("check-store", "--repo", "Wen-2027/LOTTO_STUDIO")
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("停止：輸入中斷", done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_the_run_still_writes_its_report(self) -> None:
        if hands_off(datetime.now(timezone.utc)):
            self.skipTest("reserved hours: run does not start")
        head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], check=True,
                              capture_output=True, text=True).stdout.strip()
        with tempfile.TemporaryDirectory() as temp:  # empty: the first question comes
            done = self.tool("run", "--sha", head, "--digest", code_digest(ROOT),
                             "--work", temp, "--kept", temp)
            self.assertEqual(done.returncode, 1, done.stderr)
            self.assertIn("停止：輸入中斷", done.stderr)
            self.assertNotIn("Traceback", done.stderr)
            reports = list(Path(temp).glob("report-*.txt"))
            self.assertEqual(len(reports), 1, done.stdout)
            report = reports[0].read_text("utf-8")
        self.assertIn("結果 STOP 1\n", report)
        self.assertIn("步驟 前置=失敗\n", report)


@POSIX
class BackupTest(Temporary):
    def setUp(self) -> None:
        super().setUp()
        self.share, self.to = self.top / "share", self.top / "backup"
        self.data = empty_data(self.share / "data")
        self.taken = snapshot.create(self.data, head_commit())
        self.release = Path(self.taken["path"])
        self.login = f"{getpass.getuser()}@127.0.0.1"

    def sent(self, command: str) -> Path:
        """What the real sh sends for a command of the product, unpacked."""
        done = subprocess.run(["sh", "-c", command], capture_output=True, check=True)
        into = Path(tempfile.mkdtemp(dir=self.top))
        with tarfile.open(fileobj=io.BytesIO(done.stdout)) as tar:
            tar.extractall(into, filter="data")
        found, = into.iterdir()
        return found

    def test_complete_and_repeatable(self) -> None:
        """Without ssh: the sent command, then the product's copy, check and restore drill."""
        (self.release / "@eaDir").mkdir()  # added by DSM later
        (self.release / "@eaDir" / "x").touch()
        (self.data / "releases" / ".tmp-abc").mkdir()  # a snapshot being made
        send = owner_pc.SEND.format(share=self.share)
        first = self.sent(send)
        self.assertEqual(first.name, self.release.name)
        work = self.top / "listed"
        owner_pc.copy_listed(first, work)
        self.assertEqual(owner_pc.drill(work, self.taken["sums_sha256"], self.top), [])
        self.assertFalse((work / "@eaDir").exists())
        newer = Path(snapshot.create(empty_data(self.data, "P"), head_commit())["path"])
        self.assertNotEqual(newer, self.release)
        self.assertEqual(self.sent(send).name, newer.name)  # the older one stays where it is
        self.assertTrue(self.release.is_dir())

    @unittest.skipUnless(shutil.which("ssh"), "no ssh here")
    def test_a_failure_leaves_nothing_in_the_way(self) -> None:
        """Real ssh towards a closed port of this machine: logged as failed, nothing kept."""
        for attempt in (1, 2):
            code, text = call("backup", "--ssh", self.login, "--port", closed_port(),
                              "--key", self.top / "absent", "--to", self.to)
            self.assertEqual(code, 1, text)
            self.assertEqual({p.name for p in self.to.iterdir()}, {"backup_log.jsonl"})
            lines = (self.to / "backup_log.jsonl").read_text("utf-8").splitlines()
            self.assertEqual([json.loads(line)["ok"] for line in lines], [False] * attempt)

    def test_a_kept_backup_is_never_lost(self) -> None:
        """Real: a changed byte is seen as damage. Static: backup() moves aside, never deletes."""
        kept = self.to / self.release.name
        owner_pc.copy_listed(self.release, kept)
        self.assertEqual(owner_pc.damage(kept), [])
        table = kept / "canonical" / "draws_L.csv"
        table.write_bytes(table.read_bytes() + b"\n")
        self.assertEqual(owner_pc.damage(kept), ["changed: canonical/draws_L.csv"])
        body = function("backup")
        names = {ast.unparse(n.func).rpartition(".")[2] for n in ast.walk(body)
                 if isinstance(n, ast.Call)}
        self.assertFalse(names & {"rmtree", "unlink", "remove", "rmdir", "replace"})
        self.assertIn("kept.rename(aside / name)", ast.unparse(body))

    def test_a_backup_in_use_is_not_taken_for_damaged(self) -> None:
        """Real: a list that cannot be read at all (a folder stands there) raises; it is not
        called damaged. A file held open by another Windows program is not covered."""
        kept = self.to / self.release.name
        owner_pc.copy_listed(self.release, kept)
        (kept / "SHA256SUMS").unlink()
        (kept / "SHA256SUMS").mkdir()
        with self.assertRaises(OSError):
            owner_pc.damage(kept)

    def test_other_content_under_the_same_name_does_not_replace_it(self) -> None:
        """Static only."""
        guard = next(n for n in ast.walk(function("backup")) if isinstance(n, ast.If)
                     and ast.unparse(n.test) == "sha256_file(kept / SUMS_NAME) != expect")
        self.assertIsInstance(guard.body[0], ast.Raise)

    @unittest.skipUnless(shutil.which("ssh-keygen"), "no ssh-keygen here")
    def test_key_can_only_send(self) -> None:
        """A really generated key; the line backup_key() writes; the real sh that registers
        it and the forced command of that line. sshd and its `restrict` are not covered."""
        key, home = self.top / "key", self.top / "home"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "lotto-backup",
                        "-f", str(key)], check=True)
        public = key.with_name("key.pub").read_text("utf-8").strip()
        written = next(n.value for n in ast.walk(function("backup_key")) if isinstance(n, ast.Assign)
                       and ast.unparse(n.targets[0]) == "line")
        line = eval(compile(ast.Expression(written), "owner_pc", "eval"),
                    {"SEND": owner_pc.SEND}, {"share": str(self.share), "public": public})
        home.mkdir()
        subprocess.run(["sh", "-c", owner_pc.ALLOW], input=line.encode(), check=True,
                       env={**os.environ, "HOME": str(home)})
        listed = home / ".ssh" / "authorized_keys"
        self.assertEqual(listed.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(listed.stat().st_mode & 0o777, 0o600)
        entry, = [text for text in listed.read_text("utf-8").splitlines() if text]
        self.assertTrue(entry.startswith('restrict,command="'))
        self.assertTrue(entry.endswith(f'" {public}'))
        self.assertNotIn('"', owner_pc.SEND)
        self.assertEqual(self.sent(entry.split('"')[1]).name, self.release.name)

    @unittest.skipUnless(shutil.which("ssh") and shutil.which("ssh-keygen"), "no ssh here")
    def test_key_refused_by_the_nas(self) -> None:
        """Only the case of no connection at all: a real key is made, registering fails."""
        key = self.top / "new" / "key"
        code, text = call("backup-key", "--ssh", self.login, "--port", closed_port(), "--key", key)
        self.assertEqual(code, 1)
        self.assertIn("手動備份", text)
        self.assertTrue(key.with_name("key.pub").read_text("utf-8").startswith("ssh-ed25519 "))

    def test_unsafe_arguments(self) -> None:
        """Refused by their form; nothing is started."""
        with mock.patch.object(owner_pc.subprocess, "run", wraps=subprocess.run) as run:
            for argv, told in ((("--ssh", self.login, "--share", "/volume1/x; rm y"), "--share 的格式"),
                               ((f"--ssh=-oProxyCommand={self.login}",), "--ssh 的格式")):
                code, text = call("backup", *argv, "--to", self.to)
                self.assertEqual(code, 1, text)
                self.assertIn(told, text)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()

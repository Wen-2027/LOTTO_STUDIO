"""The NAS installer against a pretended Docker. No container, no network, no draw data.

Standard library and Python 3.8 syntax, like install.py: it can be run on 3.8 as well.
"""
from __future__ import annotations

import ast
import contextlib
import hashlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy" / "nas"))

import install  # noqa: E402
import nas_run  # noqa: E402

TAIPEI = timezone(timedelta(hours=8))
SHA = "a" * 40
STAMP = "20000101T000000Z"
DOCKER, COMPOSE = "/bin/docker", "/bin/docker-compose"
# Everything the installer may ever ask of Docker. No stop/rm/prune of anything else.
DOCKER_VERBS = {"info", "ps", "inspect"}
COMPOSE_VERBS = {"config", "pull", "run", "up", "ps", "stop", "version"}


class FakeNas(install.Nas):
    """Real files below a temporary share; every command is recorded and answered."""

    def __init__(self, root: Path) -> None:
        super().__init__(root, root / "incoming" / "code")
        self.docker, self.compose_bin = DOCKER, COMPOSE
        self.calls: list = []
        self.fail = ""        # words of the command that shall fail
        self.others_rows = "id1\tUp 3 days\tother\nid2\tExited (0) 2 days ago\t\n"
        self.name_rows = ""
        self.port = None

    def run(self, command, ok=(0,), show=False, extra=None):
        self.calls.append(command)
        text = " ".join(command)
        if self.fail and self.fail in text:
            raise install.Stop("pretended failure")
        if command[0] == DOCKER:
            return self.answer_docker(command, text)
        if "restore" in command and "--to" in command:
            seed, work = (v.split(":")[0] for v in command if v.endswith((":/seed:ro", ":/restore")))
            # Like the real restore: contents only, not the seed's read-only mode.
            shutil.copytree(seed, str(Path(work) / "data"), copy_function=shutil.copyfile)
        if "snapshot" in command:
            return json.dumps({"path": "/data/releases/x", "sums_sha256": "0" * 64})
        if "status" in command:
            return json.dumps({"problems": ["never_ran"]})
        if "-c" in command:
            return "ok\n"
        return "box1\n" if command[-3:] == ["ps", "-q", "updater"] else "1.28.5\n"

    def answer_docker(self, command, text):
        if command[1] == "info":
            return json.dumps({"ServerVersion": "20.10.3", "MemoryLimit": True})
        if command[1] == "inspect":
            code = self.root / "code"
            return json.dumps([{
                "State": {"Running": True}, "RestartCount": 0,
                "HostConfig": {"PortBindings": self.port, "Privileged": False,
                               "ReadonlyRootfs": True},
                "NetworkSettings": {"Ports": {}}, "Config": {"User": "61041:61041"},
                "Mounts": [{"Type": "bind", "Source": str(code)}]}])
        return self.name_rows if "--filter" in command else self.others_rows


class Base(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "share"
        for target, name, value in (
                (install, "SHARE", re.compile(r".*/share")), (install, "guard_time", lambda *a: None),
                (install.os, "geteuid", lambda: 0), (install.os, "chown", lambda *a: None),
                (install, "MIN_DISK", 0), (install, "MIN_MEMORY", 0)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.hand_over(SHA)
        self.nas = FakeNas(self.root)

    def hand_over(self, sha: str, mark: str = "", data: bool = True) -> None:
        code, incoming = self.root / "incoming" / "code", self.root / "incoming"
        shutil.rmtree(str(code), ignore_errors=True)
        for name in ("src", "scripts", "deploy/nas"):
            (code / name).mkdir(parents=True)
            (code / name / "a.py").write_text(f"# abstract {mark}\n", "utf-8")
        for name in nas_run.CODE_FILES:
            shutil.copyfile(str(ROOT / name), str(code / name))
        note = {"sha": sha, "digest": nas_run.code_digest(code)}
        if data:
            snapshot = incoming / "snapshot" / STAMP
            names = ("manifest.jsonl", "canonical/draws_L.csv", "canonical/draws_P.csv")
            for name in names:
                (snapshot / name).parent.mkdir(parents=True, exist_ok=True)
                (snapshot / name).write_text("header\nabstract row\n", "utf-8")
            (snapshot / "@eaDir").mkdir(exist_ok=True)  # what DSM may add
            (snapshot / "@eaDir" / "x").write_text("x", "utf-8")
            sums = "".join("%s  %s\n" % ("0" * 64, name) for name in names).encode()
            (snapshot / "SHA256SUMS").write_bytes(sums)
            note.update(snapshot=STAMP, sums_sha256=hashlib.sha256(sums).hexdigest())
        (incoming / "handover.json").write_text(json.dumps(note), "utf-8")

    def quiet(self, work) -> str:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            work()
        return out.getvalue()

    def stops(self, text: str, work) -> str:
        with self.assertRaisesRegex(install.Stop, text) as caught:
            self.quiet(work)
        return str(caught.exception)

    def files(self) -> set:
        return {str(p.relative_to(self.root)) for p in self.root.rglob("*")}


class CheckTest(Base):
    def test_changes_nothing_and_starts_nothing(self) -> None:
        before = self.files()
        self.quiet(self.nas.check)
        self.assertEqual(self.files(), before)
        verbs = {c[1] for c in self.nas.calls if c[0] == DOCKER}
        self.assertEqual(verbs, {"info", "ps"})
        self.assertFalse([c for c in self.nas.calls if {"run", "up", "pull"} & set(c)])

    def test_refusals(self) -> None:
        with mock.patch.object(install.os, "geteuid", lambda: 1000):
            self.stops("root", self.nas.check)
        with mock.patch.object(install.os, "uname", lambda: mock.Mock(machine="aarch64")):
            self.stops("aarch64", self.nas.check)
        with mock.patch.object(install, "SHARE", re.compile("/volume1/x")):
            self.stops("共用資料夾", self.nas.check)
        with mock.patch.object(install, "MIN_DISK", 1 << 80):
            self.stops("空間", self.nas.check)
        with mock.patch.object(install, "ID", 0):
            self.stops("編號 0", self.nas.check)
        self.nas.docker = ""
        self.stops("docker", self.nas.check)

    def test_name_used_by_someone_else(self) -> None:
        for rows in ("\n", "/volume1/elsewhere\n", f"{self.root}-2/code\n"):
            with self.subTest(rows=rows):
                self.nas.name_rows = rows
                self.stops("不屬於本資料夾", self.nas.check)
        self.nas.name_rows = f"{self.root}/code/{SHA}/deploy/nas\n"
        self.quiet(self.nas.check)

    def test_changed_code_or_snapshot_list(self) -> None:
        for name in ("src/a.py", *nas_run.CODE_FILES):
            with self.subTest(name=name):
                path = self.root / "incoming" / "code" / name
                old = path.read_bytes()
                path.write_bytes(old + b"#\n")
                self.stops("稽核版本不符", self.nas.check)
                path.write_bytes(old)
        sums = self.root / "incoming" / "snapshot" / STAMP / "SHA256SUMS"
        sums.write_bytes(sums.read_bytes() + b"0  ../../x\n")
        self.stops("清單", self.nas.check)
        self.hand_over(SHA, data=False)
        self.stops("尚未交付", self.nas.check)

class GuardTest(unittest.TestCase):
    def test_window_in_taipei_time(self) -> None:
        def refused(hour: int, minute: int, lead: int = 0) -> bool:
            now = datetime(2000, 1, 1, hour, minute, tzinfo=TAIPEI).astimezone(timezone.utc)
            try:
                install.guard_time(lead, now)
            except install.Stop:
                return True
            return False

        self.assertEqual([refused(19, 44), refused(19, 45), refused(20, 14), refused(20, 15)],
                         [False, True, True, False])
        self.assertEqual([refused(19, 14, 30), refused(19, 15, 30), refused(0, 30, 30)],
                         [False, True, False])

    def test_every_compose_command_is_guarded(self) -> None:
        nas = FakeNas(Path("/abstract"))
        with mock.patch.object(install, "guard_time", side_effect=install.Stop("busy")):
            for work in (nas.check, lambda: nas.compose(Path("x"), "up")):
                with self.assertRaises(install.Stop):
                    work()
        self.assertEqual(nas.calls, [])


class InstallTest(Base):
    def test_first_installation(self) -> None:
        out = self.quiet(self.nas.install)
        self.assertIn("[10/10]", out)
        self.assertNotIn("id1", out)  # nothing about other containers is shown
        env = self.nas.settings(self.nas.config)
        self.assertEqual((env["LOTTO_CODE_SHA"], env["LOTTO_ROOT"]), (SHA, str(self.root)))
        self.assertFalse([k for k in env if "BUNDLE" in k])  # publishing stays off
        self.assertEqual(self.nas.config.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.nas.config.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.root / "current").resolve(), self.root / "code" / SHA)
        self.assertTrue((self.root / "data" / "manifest.jsonl").exists())
        self.assertFalse([f for f in self.files() if f.startswith("data") and "@eaDir" in f])
        self.assertEqual([p for p in self.root.glob("restoring-*")], [])
        for call in self.nas.calls:
            if call[0] == DOCKER:
                self.assertIn(call[1], DOCKER_VERBS)
            else:
                self.assertEqual(call[1:3], ["-p", install.PROJECT] if "version" not in call
                                 else ["version", "--short"])
                self.assertTrue(COMPOSE_VERBS & set(call), call)
            self.assertFalse({"down", "rm", "kill", "prune", "rmi", "--remove-orphans", "--ports",
                              "--service-ports", "-P"} & set(call), call)

    def test_repeating_keeps_data_and_packages(self) -> None:
        self.quiet(self.nas.install)
        data = self.root / "data" / "manifest.jsonl"
        data.write_text("grown\n", "utf-8")
        self.nas.calls.clear()
        self.quiet(self.nas.install)
        self.assertEqual(data.read_text("utf-8"), "grown\n")
        self.assertFalse([c for c in self.nas.calls if "setup" in c or "--to" in c])
        self.assertFalse(self.nas.previous.exists())

    def test_upgrade_and_rollback(self) -> None:
        self.quiet(self.nas.install)
        with self.nas.config.open("a", encoding="utf-8") as out:
            out.write("LOTTO_EXTRA=kept\n")
        self.hand_over("b" * 40, mark="new", data=False)
        self.quiet(self.nas.install)
        self.assertEqual((self.root / "current").resolve().name, "b" * 40)
        self.assertEqual(self.nas.settings(self.nas.config)["LOTTO_EXTRA"], "kept")
        self.assertTrue((self.root / "code" / SHA).is_dir())  # the old version stays
        for expected in (SHA, "b" * 40):  # a second rollback goes forward again
            self.assertIn(expected, self.quiet(self.nas.rollback))
            self.assertEqual((self.root / "current").resolve().name, expected)
            self.assertEqual(self.nas.settings(self.nas.config)["LOTTO_CODE_SHA"], expected)

    def test_rollback_of_the_first_version_only_stops_the_updater(self) -> None:
        self.stops("尚未安裝", self.nas.rollback)
        self.quiet(self.nas.install)
        before = self.files()
        self.nas.calls.clear()
        self.assertIn("已停止", self.quiet(self.nas.rollback))
        self.assertEqual([c[-2:] for c in self.nas.calls], [["stop", "updater"]])
        self.assertEqual(self.files(), before)

    def test_a_failed_step_stops_and_can_be_repeated(self) -> None:
        for words, step in (("pull updater", "下載映像"), ("-T setup", "安裝並測試套件"),
                            ("--to /restore/data", "還原驗收資料"), ("up -d", "啟動更新服務")):
            with self.subTest(step=step):
                self.nas.fail = words
                text = self.stops(f"「{step}」未完成", self.nas.install)
                self.assertIn("已完成：前置檢查", text)
                self.assertIn("rollback", text)
                self.assertIn(words, " ".join(self.nas.calls[-1]))  # nothing ran after it
                self.assertFalse(self.nas.config.exists())  # not switched
        self.nas.fail = ""
        self.quiet(self.nas.install)

    def test_problems_after_the_start_are_reported(self) -> None:
        self.nas.port = {"80/tcp": [{"HostPort": "80"}]}
        self.stops("無連接埠", self.nas.install)
        self.nas.port = None
        rows = iter(["id1\tUp 3 days\tother\n", "id1\tExited (0) now\tother\n"])
        with mock.patch.object(self.nas, "others", side_effect=lambda: [next(rows)]):
            self.stops("其他容器的狀態", self.nas.install)


class CommandTest(unittest.TestCase):
    def test_real_run_reports_failure_and_hides_our_variables(self) -> None:
        nas = install.Nas(Path("/abstract"), ROOT)
        code = "import os,sys;print([k for k in os.environ if k.startswith('LOTTO_')]);sys.exit(%d)"
        with mock.patch.dict(install.os.environ, {"LOTTO_ROOT": "/wrong"}):
            self.assertEqual(nas.run([sys.executable, "-c", code % 0]).strip(), "[]")
            with self.assertRaisesRegex(install.Stop, "結束碼 7"):
                nas.run([sys.executable, "-c", code % 7])
        with self.assertRaises(install.Stop):
            nas.run(["/no/such/program"])

    def test_unknown_command(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            for argv in ([], ["remove"], ["install", "x"], ["cli"]):
                self.assertEqual(install.main(argv), 2)

    def test_syntax_of_dsm_python(self) -> None:
        for name in ("install.py", "nas_run.py"):
            text = (ROOT / "deploy" / "nas" / name).read_text("utf-8")
            ast.parse(text, feature_version=(3, 8))


if __name__ == "__main__":
    unittest.main()

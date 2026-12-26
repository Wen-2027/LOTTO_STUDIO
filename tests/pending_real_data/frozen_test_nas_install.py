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
import subprocess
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
        self.exit_code = 1    # exit code of what the last answer came from
        # running, paused, started at, Compose project
        self.boxes = {"id1": ["true", "false", "2000-01-01T00:00:00Z", "other"],
                      "id2": ["false", "false", "2000-01-01T00:00:00Z", ""],
                      "id3": ["true", "true", "2000-01-01T00:00:00Z", ""],
                      "ours": ["true", "false", "2000-01-01T00:00:00Z", install.PROJECT]}
        self.while_away = lambda: None  # what other projects do as the updater starts
        self.name_rows = ""
        self.port = None
        self.leftovers: dict = {}  # state: container ids
        self.leaks: list = []  # answers of root_only, in order; the real one needs root

    def root_only(self):
        if self.leaks and self.leaks.pop(0):
            raise install.Stop("可被 root 以外的帳號讀取")

    def run(self, command, ok=(0,), show=False, extra=None):
        self.calls.append(command)
        self.ended = self.exit_code
        text = " ".join(command)
        if self.fail and self.fail in text:
            raise install.Stop("pretended failure")
        if command[0] == DOCKER:
            return self.answer_docker(command, text)
        if "up" in command:
            self.while_away()
            self.boxes["ours"][2] += "x"  # replaced: our own container is none of the others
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
        if command[1] == "rm":
            return ""
        if "oneoff=True" in text:
            return "\n".join(self.leftovers.get(command[-1].partition("=")[2], []))
        if command[1] == "info":
            return json.dumps({"ServerVersion": "20.10.3", "MemoryLimit": True})
        if "--type" in command:
            ids = command[command.index("--format") + 2:]
            if not ids or set(ids) - set(self.boxes):
                raise install.Stop("No such container")
            return "".join("\t".join([box, *self.boxes[box]]) + "\n" for box in ids)
        if command[1] == "inspect":
            code = self.root / "code"
            return json.dumps([{
                "State": {"Running": True}, "RestartCount": 0,
                "HostConfig": {"PortBindings": self.port, "Privileged": False,
                               "ReadonlyRootfs": True},
                "NetworkSettings": {"Ports": {}}, "Config": {"User": "61041:61041"},
                "Mounts": [{"Type": "bind", "Source": str(code)}]}])
        return self.name_rows if "--filter" in command else "\n".join(self.boxes)


class Base(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "share"
        for target, name, value in (
                (install, "SHARE", re.compile(r".*/share")), (install, "guard_time", lambda *a: None),
                (install.os, "geteuid", lambda: 0), (install.os, "chown", lambda *a, **k: None),
                (install, "MIN_DISK", 0), (install, "MIN_MEMORY", 0)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.hand_over(SHA)
        self.nas = FakeNas(self.root)
        self.nas.digest = self.digest

    def hand_over(self, sha: str, mark: str = "", data: bool = True) -> None:
        code, incoming = self.root / "incoming" / "code", self.root / "incoming"
        shutil.rmtree(str(code), ignore_errors=True)
        for name in ("src", "scripts", "deploy/nas"):
            (code / name).mkdir(parents=True)
            (code / name / "a.py").write_text(f"# abstract {mark}\n", "utf-8")
        for name in nas_run.CODE_FILES:
            shutil.copyfile(str(ROOT / name), str(code / name))
        self.digest = nas_run.code_digest(code)
        note = {"sha": sha, "digest": "0" * 64}  # only the command line counts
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

    def test_hours_the_one_key_run_keeps_off(self) -> None:
        def off(hour: int, minute: int) -> bool:
            return nas_run.hands_off(datetime(2000, 1, 1, hour, minute, tzinfo=TAIPEI))

        for start, end in (((19, 15), (20, 15)), ((0, 15), (4, 30))):
            self.assertTrue(off(*start) and off(end[0], end[1] - 1))
            self.assertFalse(off(start[0], start[1] - 1) or off(*end))

    def test_every_compose_command_is_guarded(self) -> None:
        nas = FakeNas(Path("/abstract"))
        with mock.patch.object(install, "guard_time", side_effect=install.Stop("busy")):
            for work in (nas.check, lambda: nas.compose(Path("x"), "up")):
                with self.assertRaises(install.Stop):
                    work()
        self.assertEqual(nas.calls, [])


class InstallTest(Base):
    def test_first_installation(self) -> None:
        (self.root / "incoming" / "code" / "src" / "a.so").write_text("x", "utf-8")
        out = self.quiet(self.nas.install)
        self.assertEqual(sorted(p.name for p in (self.root / "code" / SHA / "src").iterdir()),
                         ["a.py"])  # what the digest does not cover is not deployed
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

    def test_leftovers_of_an_interrupted_run_are_removed(self) -> None:
        self.nas.leftovers = {"created": ["left1"], "exited": ["left2", "left3"],
                              "running": ["busy"]}
        self.quiet(self.nas.install)
        removed = [c for c in self.nas.calls if "rm" in c[:2]]
        self.assertEqual(removed, [[DOCKER, "rm", box] for box in ("left1", "left2", "left3")])
        asked = [c for c in self.nas.calls if "label=com.docker.compose.oneoff=True" in c]
        self.assertEqual(len(asked), 3)
        for call in asked:  # nobody else's, and never one of a service
            self.assertEqual(call[1:5], ["ps", "-a", "-q", "--filter"])
            self.assertIn(f"label=com.docker.compose.project={install.PROJECT}", call)
        text = [" ".join(c) for c in self.nas.calls]
        self.assertLess(text.index(f"{DOCKER} rm left3"),
                        next(i for i, line in enumerate(text) if "-T setup" in line))

    def test_upgrade_and_rollback(self) -> None:
        self.quiet(self.nas.install)
        with self.nas.config.open("a", encoding="utf-8") as out:
            out.write("LOTTO_EXTRA=kept\n")
        self.hand_over("b" * 40, mark="new", data=False)
        self.stops("稽核版本不符", self.nas.install)  # still the old digest in the command
        self.nas.digest = self.digest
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
                self.assertEqual("不需要 rollback" in text, step != "啟動更新服務")
                self.assertIn(words, " ".join(self.nas.calls[-1]))  # nothing ran after it
                self.assertFalse(self.nas.config.exists())  # not switched
        self.nas.fail = ""
        self.quiet(self.nas.install)

    def test_rollback_after_an_unfinished_installation(self) -> None:
        def unfinished(words: str) -> str:
            self.nas.fail = words
            text = self.stops("未完成", self.nas.install)
            self.nas.fail = ""
            self.nas.calls.clear()
            return text

        unfinished("up -d")  # the first installation: nothing to go back to
        self.assertIn("更新服務已停止", self.quiet(self.nas.rollback))
        self.assertEqual([c[-2:] for c in self.nas.calls], [["stop", "updater"]])
        self.quiet(self.nas.install)
        for versions, sha in enumerate(("b" * 40, "c" * 40), 1):
            self.hand_over(sha, mark=sha, data=False)
            self.nas.digest = self.digest
            used = self.nas.code(self.nas.config).name
            for words in ("pull updater", "up -d"):
                with self.subTest(versions=versions, words=words):
                    text = unfinished(words)
                    self.assertEqual("仍照常執行，不需要 rollback" in text, words != "up -d")
                    self.assertIn("沒有完成切換", self.quiet(self.nas.rollback))
                    self.assertEqual([c[-4:] for c in self.nas.calls],
                                     [["up", "-d", "--no-deps", "updater"]])
                    self.assertIn(str(self.nas.config), self.nas.calls[0])
                    self.assertEqual(self.nas.code(self.nas.config).name, used)
                    self.assertFalse(self.nas.pending.exists())
            self.quiet(self.nas.install)

    def test_every_answer_of_due_is_accepted(self) -> None:
        """Which code `due` returns depends on the day; an upgrade must work on each."""
        code = ast.parse((ROOT / "scripts" / "data_cli.py").read_text("utf-8"))
        due = next(f for f in code.body if getattr(f, "name", "") == "due_cmd")
        codes = {n.value for r in ast.walk(due) if isinstance(r, ast.Return)
                 for n in ast.walk(r.value) if isinstance(n, ast.Constant)
                 and type(n.value) is int}
        self.assertIn(nas_run.DAILY_USEFUL, codes)
        accepted = []
        real = self.nas.run

        def run(command, ok=(0,), **more):
            if "due" in command:
                accepted.append(set(ok))
            return real(command, ok=ok, **more)

        with mock.patch.object(self.nas, "run", run):
            self.quiet(self.nas.install)
        self.assertTrue(accepted)
        for ok in accepted:
            self.assertEqual(codes - ok, set())

    def test_problems_after_the_start_are_reported(self) -> None:
        self.nas.port = {"80/tcp": [{"HostPort": "80"}]}
        self.assertIn("新版已啟用", self.stops("無連接埠", self.nas.install))
        self.nas.port = None

    def other_projects(self, change) -> str:
        """An installation while other projects change their containers."""
        self.nas.boxes = FakeNas(self.root).boxes
        self.nas.while_away = lambda: change(self.nas.boxes)
        try:
            return self.quiet(self.nas.install)
        finally:
            self.nas.while_away = lambda: None

    def test_other_projects_may_go_on_working(self) -> None:
        started = ["true", "false", "2000-01-02T00:00:00Z", ""]
        for change, new in ((lambda boxes: None, 0),
                            (lambda boxes: boxes.update(new=started, new2=["false", *started[1:]]), 2),
                            (lambda boxes: boxes.update(id2=started), 0)):  # one that was stopped
            shown = self.other_projects(change)
            self.assertIn(f"其他容器 3 個：消失 0 個；停止、暫停或重啟 0 個；新增 {new} 個", shown)
            self.assertNotRegex(shown, r"id[123]|new")
        self.assertEqual(self.nas.facts["others"], [0, 0, 0])

    def test_no_other_container(self) -> None:
        self.nas.boxes = {"ours": self.nas.boxes["ours"]}
        self.assertIn("其他容器 0 個", self.quiet(self.nas.install))
        with mock.patch.object(self.nas, "run", lambda *a, **k: ""):  # no container at all
            self.assertEqual(self.nas.others(), {})

    def test_harm_to_another_container_is_a_failure(self) -> None:
        now, then = "2000-01-02T00:00:00Z", "2000-01-01T00:00:00Z"
        for change, wanted in (
                (lambda boxes: boxes.pop("id2"), "消失 1 個；停止、暫停或重啟 0 個"),  # a stopped one
                (lambda boxes: boxes.pop("id1"), "消失 1 個；停止、暫停或重啟 0 個"),
                (lambda boxes: boxes.update(id1=["true", "false", now, ""]), "重啟 1 個"),
                (lambda boxes: boxes.update(id1=["false", "false", then, ""]), "重啟 1 個"),
                (lambda boxes: boxes.update(id1=["true", "true", then, ""]), "重啟 1 個"),
                (lambda boxes: (boxes.pop("id1"), boxes.update(new=["true", "false", now, ""])),
                 "消失 1 個；停止、暫停或重啟 0 個；新增 1 個")):
            with self.subTest(wanted=wanted):
                text = self.stops(wanted, lambda: self.other_projects(change))
                self.assertIn("「確認其他容器未受影響」未完成", text)
                self.assertNotRegex(text, r"id[123]")

    def test_others_that_cannot_be_read_stop_before_any_change(self) -> None:
        self.nas.fail = "--type container"
        self.stops("「記錄其他容器狀態」未完成：讀不到其他容器", self.nas.install)
        self.assertFalse(self.nas.config.parent.exists() or (self.root / "code").exists())
        self.nas.fail = ""
        for answer in ("Warning: x\n", "id1\ttrue\n"):
            with mock.patch.object(self.nas, "run", lambda *a, **k: answer):
                self.stops("讀不到其他容器", self.nas.others)
        rows = iter([["id1", "gone"], ["id1"]])  # one ends between the two commands
        real = self.nas.run
        with mock.patch.object(self.nas, "run", lambda command, *a, **k: (
                "\n".join(next(rows)) if "ps" in command else real(command))):
            self.assertEqual(list(self.nas.others()), ["id1"])


class LinkTest(unittest.TestCase):
    """The venv the image makes holds absolute links; ``chown`` is the real one here."""

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name).resolve()
        self.folder = self.top / "share" / "deps"
        (self.folder / "bin").mkdir(parents=True)
        (self.folder / "bin" / "plain").write_text("x", "utf-8")
        self.nas = install.Nas(self.top / "share", ROOT)

    def own(self) -> list:
        """As root to another number (a real change), else to our own."""
        user = install.ID if install.os.geteuid() == 0 else install.os.geteuid()
        seen, chown = [], install.os.chown

        def spy(path: str, *owner: int, follow_symlinks: bool = True) -> None:
            seen.append((path, follow_symlinks))
            if user == install.ID:
                chown(path, *owner, follow_symlinks=follow_symlinks)

        def give_back() -> None:  # a root without CAP_DAC_OVERRIDE could not delete them
            for item in [self.folder, *self.folder.rglob("*")]:
                chown(str(item), 0, 0, follow_symlinks=False)

        if user == install.ID:
            self.addCleanup(give_back)
        with mock.patch.object(install.os, "chown", spy):
            self.nas.own(self.folder, user, 0o755, 0o755)
        return seen

    def test_a_dangling_link_is_no_obstacle(self) -> None:
        (self.folder / "bin" / "python").symlink_to("/no/such/python")
        self.assertEqual(len(self.own()), 4)
        self.assertEqual((self.folder / "bin" / "plain").stat().st_mode & 0o777, 0o755)

    def test_nothing_outside_the_folder_is_changed(self) -> None:
        outside = self.top / "outside"
        outside.mkdir()
        (outside / "file").write_text("x", "utf-8")
        for path, mode in ((outside / "file", 0o600), (outside, 0o700)):
            path.chmod(mode)
        (self.folder / "bin" / "python").symlink_to(outside / "file")
        (self.folder / "lib64").symlink_to(outside, target_is_directory=True)

        def state() -> list:
            found = [p.stat() for p in (outside, outside / "file")]
            return [(s.st_uid, s.st_gid, s.st_mode) for s in found]

        before = state()
        seen = self.own()
        self.assertEqual(state(), before)
        self.assertFalse([path for path, _ in seen if path.startswith(str(outside))])
        self.assertEqual({follow for _, follow in seen}, {False})


class CommandTest(unittest.TestCase):
    def test_only_files_the_digest_covers_are_deployed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("a.py", "a.so", "run.sh"):
                Path(tmp, name).write_text("x", "utf-8")
            Path(tmp, "sub").mkdir()
            Path(tmp, "link.py").symlink_to("a.py")
            names = ["a.py", "a.so", "run.sh", "sub", "link.py"]
            self.assertEqual(install.not_code(tmp, names), ["a.so", "run.sh", "link.py"])

    def test_files_in_the_folder_do_not_stand_in_for_modules(self) -> None:
        self.assertNotIn("sys.path.insert", Path(install.__file__).read_text("utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("install.py", "nas_run.py"):
                shutil.copyfile(str(ROOT / "deploy" / "nas" / name), str(Path(tmp, name)))
            for name in ("signal.py", "nas_run.so", "json.py"):
                Path(tmp, name).write_text("raise SystemExit(99)\n", "utf-8")
            done = subprocess.run([sys.executable, "-I", "-B", str(Path(tmp, "install.py"))],
                                  stderr=subprocess.PIPE)
        self.assertEqual(done.returncode, 2)

    def test_real_run_reports_failure_and_hides_our_variables(self) -> None:
        nas = install.Nas(Path("/abstract"), ROOT)
        code = "import os,sys;print([k for k in os.environ if k.startswith('LOTTO_')]);sys.exit(%d)"
        with mock.patch.dict(install.os.environ, {"LOTTO_ROOT": "/wrong"}):
            self.assertEqual(nas.run([sys.executable, "-c", code % 0]).strip(), "[]")
            with self.assertRaisesRegex(install.Stop, "結束碼 7"):
                nas.run([sys.executable, "-c", code % 7])
        with self.assertRaises(install.Stop):
            nas.run(["/no/such/program"])

    def test_compose_finds_docker_whatever_path_sudo_gives(self) -> None:
        # Compose 1.28.5 `run` starts `docker` by name; sudo on DSM has no folder with it.
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("docker", "docker-compose"):
                Path(tmp, name).write_text("#!/bin/sh\nexec docker-child\n", "utf-8")
                Path(tmp, name).chmod(0o755)
            Path(tmp, "docker-child").write_text("#!/bin/sh\necho found\n", "utf-8")
            Path(tmp, "docker-child").chmod(0o755)
            nas = install.Nas(Path("/abstract"), ROOT)
            nas.docker, nas.compose_bin = str(Path(tmp, "docker")), str(Path(tmp, "docker-compose"))
            for environ in ({"PATH": "/no/such/folder"}, {}):
                with self.subTest(environ=environ), \
                        mock.patch.dict(install.os.environ, environ, clear=True):
                    self.assertEqual(nas.run([nas.compose_bin]).strip(), "found")
            nas.docker = ""  # not found: the current folder must not be searched instead
            with mock.patch.dict(install.os.environ, {"PATH": "/usr/bin"}, clear=True):
                shown = nas.run([sys.executable, "-c", "import os; print(os.environ['PATH'])"])
            self.assertEqual(shown.strip(), "/usr/bin")

    def test_unknown_command(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            for argv in ([], ["remove"], ["install"], ["install", "x"], ["check"], ["verify", "x"],
                         ["cli", "status"], ["install", "0" * 64, "x"], ["publish"],
                         ["publish-on", "x"], ["publish_on"], ["auto"], ["auto", "x"],
                         ["auto", "0" * 64, "x"], ["auto", "drill"]):
                self.assertEqual(install.main(argv), 2)

    def test_syntax_of_dsm_python(self) -> None:
        for name in ("install.py", "nas_run.py"):
            text = (ROOT / "deploy" / "nas" / name).read_text("utf-8")
            ast.parse(text, feature_version=(3, 8))


class PublishingTest(Base):
    # Test values only.
    TOKEN, STORE = "github_pat_" + "w" * 30, "made-up-owner/made-up-data"

    def answer(self, repo: str, *hidden: str, tty: bool = True):
        stack = contextlib.ExitStack()
        for patch in (mock.patch.object(install.sys.stdin, "isatty", lambda: tty, create=True),
                      mock.patch("builtins.input", side_effect=[repo]),
                      mock.patch.object(install.getpass, "getpass", side_effect=hidden)):
            stack.enter_context(patch)
        return stack

    def test_publishing_on_and_off(self) -> None:
        key = "A" * 43 + "="
        self.stops("尚未安裝", self.nas.publish_on)
        self.quiet(self.nas.install)
        plain = self.nas.settings(self.nas.config)
        self.hand_over("b" * 40, "new")
        self.nas.digest = self.digest
        self.quiet(self.nas.install)
        newer = self.nas.settings(self.nas.config)
        self.nas.calls.clear()
        with self.answer(self.STORE, self.TOKEN, key):
            out = self.quiet(self.nas.publish_on)
        for secret in (self.TOKEN, key, self.STORE):
            self.assertNotIn(secret, out)
            self.assertNotIn(secret, str(self.nas.calls))  # not on any command line
        asked = dict(zip(install.PUBLISHING, (self.STORE, self.TOKEN, key)))
        self.assertEqual(self.nas.settings(self.nas.config), {**newer, **asked})
        self.assertEqual(self.nas.settings(self.nas.previous), {**plain, **asked})
        self.assertEqual(self.nas.config.stat().st_mode & 0o777, 0o600)
        self.assertEqual([c[-4:] for c in self.nas.calls], [["up", "-d", "--no-deps", "updater"]])
        shown = self.quiet(self.nas.install)  # an upgrade keeps them, and says so
        self.assertIn("發布設定：有", shown)
        self.assertIn("只有 root 可讀", shown)
        self.assertNotIn(self.STORE, shown)
        self.assertEqual(self.nas.settings(self.nas.config), {**newer, **asked})
        self.nas.fail = "up -d"  # the running container still holds them: stop it at GitHub
        self.stops("刪除寫入權杖", self.nas.publish_off)
        self.nas.fail = ""
        self.quiet(self.nas.publish_off)
        self.assertIn("發布設定：無", self.quiet(self.nas.install))
        self.assertEqual(self.nas.settings(self.nas.config), newer)
        self.assertEqual(self.nas.settings(self.nas.previous), plain)  # a rollback stays off

    def test_a_mistyped_publish_setting_changes_nothing(self) -> None:
        self.quiet(self.nas.install)
        before, key = self.nas.config.read_bytes(), "A" * 43 + "="
        self.nas.calls.clear()
        for answers in (("name", self.TOKEN, key), (self.STORE, "a b", key),
                        (self.STORE, self.TOKEN + "$X", key), (self.STORE, self.TOKEN, "A" * 44),
                        (self.STORE + "\nLOTTO_UID=0", self.TOKEN, key)):
            with self.subTest(answers=answers), self.answer(*answers):
                self.stops("格式不符", self.nas.publish_on)
        with self.answer(self.STORE, self.TOKEN, key, tty=False):
            self.stops("ssh -t", self.nas.publish_on)
        with mock.patch.object(install, "guard_time", side_effect=install.Stop("busy")), \
                self.answer(self.STORE, self.TOKEN, key):
            self.stops("busy", self.nas.publish_on)
        self.assertEqual((self.nas.config.read_bytes(), self.nas.calls), (before, []))

    def test_secrets_are_not_kept_where_others_can_read_them(self) -> None:
        self.quiet(self.nas.install)
        plain, key = self.nas.settings(self.nas.config), "A" * 43 + "="
        self.nas.leaks = [True]
        with self.answer(self.STORE, self.TOKEN, key), \
                mock.patch("builtins.input", side_effect=AssertionError("asked")):
            self.stops("root 以外", self.nas.publish_on)
        self.nas.calls.clear()
        self.nas.leaks = [False, True]  # found only once they were stored
        with self.answer(self.STORE, self.TOKEN, key):
            self.stops("root 以外", self.nas.publish_on)
        self.assertEqual(self.nas.settings(self.nas.config), plain)
        self.assertEqual([c[-1] for c in self.nas.calls], ["updater"] * 2)  # with, without
        with self.answer(self.STORE, self.TOKEN, key):
            self.quiet(self.nas.publish_on)
        self.nas.leaks = [True]
        self.stops("root 以外", self.nas.verify)

    def test_every_account_but_root_is_known(self) -> None:
        text = "root:x:0:0::/:/bin/sh\nsomeone:x:1026:100::/:/bin/sh\n\n"
        with mock.patch.object(install.Path, "read_text", lambda *a: text), \
                mock.patch.object(install.os, "getgrouplist", lambda name, group: [group, 101]):
            self.assertEqual(install.Nas.accounts(), [(1026, 100, [100, 101])])

    def test_reading_is_really_tried(self) -> None:
        self.quiet(self.nas.install)
        config, root = self.nas.config.parent, install.os.getuid() == 0
        check = lambda: install.Nas.root_only(self.nas)  # noqa: E731
        self.root.parent.chmod(0o755)
        self.root.chmod(0o755)
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(
                self.nas, "accounts", lambda: [(12345, 12345, [12345])]))
            if not root:  # then nothing can be tried as another account: still a refusal
                for name in ("seteuid", "setegid", "setgroups"):
                    stack.enter_context(mock.patch.object(install.os, name, lambda *a: None))
                self.stops("root 以外", check)
                return
            before = (install.os.getresuid(), install.os.getresgid(), install.os.getgroups())
            check()
            for mode in (0o750, 0o705):  # what the mode alone shows
                config.chmod(mode)
                self.stops("root 以外", check)
            config.chmod(0o700)
            true_stat = type(config).stat
            config.chmod(0o755)  # as with an ACL: the mode looks right, reading works
            self.nas.config.chmod(0o644)
            with mock.patch.object(install.Path, "stat", lambda path, **k: mock.Mock(
                    st_uid=0, st_mode=true_stat(path).st_mode & 0o700)):
                self.stops("root 以外", check)
            self.nas.config.chmod(0o600)
            config.chmod(0o700)
            check()
            self.assertEqual((install.os.getresuid(), install.os.getresgid(), install.os.getgroups()), before)


if __name__ == "__main__":
    unittest.main()


class AutoTest(PublishingTest):
    """install.py auto: what owner_pc.py run starts on the NAS (D-083)."""
    NEW = "b" * 40
    test_publishing_on_and_off = test_a_mistyped_publish_setting_changes_nothing = None

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.object(install.nas_run, "hands_off", lambda now: False)
        patch.start()
        self.addCleanup(patch.stop)
        self.quiet(self.nas.install)
        canonical = self.root / "data" / "canonical"
        for game in "LP":
            (canonical / f"draws_{game}.csv").write_text(
                "game,period,draw_date,m1\n%s,2,2000-01-06,7\n%s,1,2000-01-03,7\n" % (game, game),
                "utf-8")
        self.garbles, self.garbage = None, ""
        real, self.breaks, self.sent = self.nas.run, None, '{"bytes": 9, "verify_key": "ed25519:x"}'

        def run(command, *args, **kwargs):
            answer = real(command, *args, **kwargs)
            if self.breaks and self.breaks(command):
                raise install.Stop("pretended failure")
            if self.garbles and self.garbles(command):
                return self.garbage
            if "publish" in command:
                return self.sent
            if command[0] == install.SCHEDULER:
                return self.tasks
            if "status" in command:
                return json.dumps({"problems": ["stale_L"], "observations_sha256":
                                   {"L": "1" * 64, "P": "2" * 64}, "games": "not passed on",
                                   "daily": {"at": "2000-01-13T16:30:05Z", "status": "stopped", "detail":
                                             "HTTP 403 at lotto.ctbcbank.com/result_all.htm; private"}})
            return answer

        self.nas.run = run
        self.tasks = ("   ID: [3]\n   Name: [private one]\n   Status: [Success]\n"
                      "   ID: [7]\n   Name: [LOTTO_STUDIO_monitor]\n   Command: [private x]\n"
                      "Last Run Time: Sat Jan  1 08:00:01 2000\n   Status: [Error(1)]\n"
                      "   ID: [8]\n   Name: [private two]\n")
        self.hand_over(self.NEW, "new", data=False)
        self.nas.digest = self.digest

    def auto(self, *extra: str, stops: str = "") -> dict:
        self.nas.facts = {"steps": {}}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            if stops:
                with self.assertRaisesRegex(install.Stop, stops):
                    self.nas.auto(*extra)
            else:
                self.nas.auto(*extra)
        last = out.getvalue().splitlines()[-1]
        self.assertTrue(last.startswith(install.MARK))
        self.assertNotIn("private", last)
        return json.loads(last[len(install.MARK):])

    def version(self) -> str:
        return self.nas.settings(self.nas.config)["LOTTO_CODE_SHA"]

    def enable(self) -> None:
        self.nas.save(self.nas.config, {**self.nas.settings(self.nas.config), **dict(
            zip(install.PUBLISHING, (self.STORE, self.TOKEN, "A" * 43 + "=")))})

    def test_everything_and_then_nothing_left_to_do(self) -> None:
        self.enable()
        log = self.root / "data" / "update_log.jsonl"
        log.write_text("".join(json.dumps({"at": f"2000-01-0{n}T00:00:00Z", "status": "ok",
                                           "detail": "private"}) + "\n" for n in range(1, 7)))
        daily = self.root / "data" / "daily"
        daily.mkdir()
        (daily / "draws_L.csv").write_text(
            "game,period,draw_date,m1,retrieved_at\nL,4,2000-01-13,7,2000-01-13T16:30:05Z\n"
            "L,3,2000-01-10,7,2000-01-10T17:45:05Z\n", "utf-8")
        (daily / "draws_P.csv").write_bytes(b"\xffprivate")
        found = self.auto("drill")
        self.assertEqual(found["held"], {"L": [2, "2000-01-13", "2000-01-13T16:30:05Z"], "P": None})
        self.assertEqual(found["daily"], ["2000-01-13T16:30:05Z", "stopped", 403])
        self.assertEqual(found["steps"], dict.fromkeys(
            ("check", "upgrade", "drill", "publish", "collect"), "ok"))
        self.assertEqual((found["old"], found["now"], self.version()), (SHA, self.NEW, self.NEW))
        self.assertEqual(found["games"]["L"], {"rows": 2, "date": "2000-01-06", "sha256": "1" * 64})
        self.assertEqual([at[:10] for at, *_ in found["updates"]],
                         [f"2000-01-0{n}" for n in range(3, 7)])
        self.assertEqual(found["monitor"], ["2000-01-01T08:00:01", 1])
        self.assertEqual(found["watch"], ["other", 1])
        for secret in (self.TOKEN, self.STORE, "not passed on", "private"):
            self.assertNotIn(secret, json.dumps(found))
        self.nas.calls.clear()
        self.sent = '{"unchanged": 1}'
        found = self.auto("drill")
        self.assertEqual(found["steps"], {"check": "ok", "upgrade": "skip", "publish": "skip",
                                          "collect": "ok"})
        self.assertFalse([c for c in self.nas.calls if "up" in c or "pull" in c])

    def test_the_site_and_status_of_a_failure(self) -> None:
        for detail, *want in (
                ("1 attempts failed at /qc_download/dq_download_json.php, last: HTTP 503",
                 "data.gov.tw", 503),  # as versions before T-31 wrote it
                ("HTTP 403 at gaze.nta.gov.tw/ntaOpenApi/restful/D423F; stopping", "gaze.nta.gov.tw", 403),
                ("1 attempts failed at cdn.taiwanlottery.com.tw/robots.txt, last: TimeoutError: x",
                 "cdn.taiwanlottery.com.tw", None),
                ("1 attempts failed at /robots.txt, last: HTTP 5031", None, None),
                ("private HTTP x", None, None), ({"import": "HTTP 503 data.gov.tw"}, None, None),
                (None, None, None)):
            with self.subTest(detail=detail):
                self.assertEqual(install.outcome({"at": "t", "status": "s", "detail": detail}),
                                 ["t", "s", *want])

    def test_a_damaged_daily_file_is_named_with_the_way_out(self) -> None:
        told = "daily/draws_L.csv: row hash mismatch at lines [2]"

        def broken(command) -> bool:
            if "--expect" in command and f"/code/{self.NEW}/" in " ".join(command):
                raise install.Stop(f"指令失敗，結束碼 1\n{told}\nchanged: daily/draws_P.csv")
            return False

        self.breaks = broken
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaisesRegex(install.Stop, "已自動回到原版本"):
            self.nas.auto()
        self.assertIn(f"sudo mv {self.root}/data/daily/draws_L.csv {self.root}/data/draws_L.bad，再重貼",
                      out.getvalue())
        self.assertNotIn("draws_P.bad", out.getvalue())  # the copy is damaged there, not the file
        told = "raw/x.bin: changed"
        out.truncate(0)
        with contextlib.redirect_stdout(out), self.assertRaises(install.Stop):
            self.nas.auto()
        self.assertNotIn("sudo mv", out.getvalue())

    def test_publishing_stays_off(self) -> None:
        self.assertEqual(self.auto()["steps"]["publish"], "off")
        self.assertFalse([c for c in self.nas.calls if "publish" in c])

    def test_labels_that_begin_with_task(self) -> None:
        self.tasks = ("Task ID: [7]\nTask name: [LOTTO_STUDIO_monitor]\n"
                      "Last Run Time: Sat Jan  1 08:00:01 2000\nStatus: [Error(1)]\n"
                      "Task ID: [8]\nTask name: [private two]\nStatus: [Success]\n")
        task = self.nas.task()
        self.assertEqual(self.nas.monitored(task), ["2000-01-01T08:00:01", 1])
        self.assertNotIn("private two", task)  # nothing of the next task is read

    def test_other_answers_of_dsm(self) -> None:
        def read() -> object:
            task = self.nas.task()
            return self.nas.monitored(task), self.nas.watched(task)[0]

        good, bad = self.tasks, "bad_format"
        for text in ("", "nonsense", good.replace("LOTTO_STUDIO_monitor", "x"),
                     good.replace("LOTTO_STUDIO_monitor", "LOTTO_STUDIO_monitor2")):
            self.tasks = text
            self.assertEqual(read(), ("no_task", "unread"))
        when = "2000-01-01T08:00:01"
        for old, new, want in (
                ("Error(1)", "Success", [when, 0]), ("[Error(1)]", "Interrupted (127)", [when, 127]),
                ("Status: [Error(1)]", "Last Run Result: 1", [when, 1]),
                ("Status: [Error(1)]\n   ID: [8]", "Status: [private]\n   ID: [8]", [when, bad]),
                ("Sat Jan  1 08:00:01 2000", "[2000/01/01 08:00:01]", [when, 1]),
                ("Sat Jan  1", "someday", [bad, 1]), ("Last Run Time", "private", [bad, 1])):
            self.tasks = good.replace(old, new)
            self.assertEqual(read(), (want, "other"), new)
        self.nas.fail = "synoschedtask"
        self.assertEqual(read(), ("no_answer", "unread"))

    def test_the_command_of_the_task(self) -> None:
        documented = re.search(r"代表這個前綴：\n\n```bash\nsudo (.+)\n",
                               (ROOT / "deploy/nas/README.md").read_text("utf-8"))[1]
        self.assertEqual(install.WATCH, f"{documented} status")
        watch, name = install.WATCH, f"Name: [{install.MONITOR}]\n"
        for told, want in (
                (f"Command: [{watch}]", "same"), (f"Command: {watch}  \nStatus: x", "same"),
                (f"Command: [#!/bin/sh\n{watch}\n]", "same"),
                ('App Args: [{"script":"%s"}]' % watch.replace("/", "\\/"), "same"),
                (f"Command: [{watch} x]", "other"), (f"Command: [echo {watch}]", "other"),
                (f"Command: [{documented} due]", "other"), ("Command: [/bin/true]", "other"),
                ('"script": "%s"' % documented, "other"), ("Command: [L3Vzci9sb2NhbA==]", "unread"),
                ("Command: []", "unread"), (f"\nID: [9]\nCommand: [{watch}]", "unread")):
            with self.subTest(told=told):
                self.tasks = name + told + "\n"
                self.assertEqual(self.nas.watched(self.nas.task())[0], want)

    def test_the_command_of_the_task_is_run_again(self) -> None:
        for answer, code, want in (('{"problems": ["private"]}', 1, 1), ('{"problems": []}', 0, 0),
                                   ("private", 1, "fail"), ('{"x": 1}', 0, "fail"), ("", 1, "fail"),
                                   ("[]", 0, "fail"), ('{"problems": 1}', 1, "fail")):
            with self.subTest(answer=answer):
                self.nas.exit_code = code
                self.garbage, self.garbles = answer, lambda command: command == install.WATCH.split()
                self.assertEqual(self.nas.watched(""), ["unread", want])
        self.garbles, self.nas.fail = None, "docker exec"
        self.assertEqual(self.nas.watched(""), ["unread", "fail"])

    def test_nothing_starts_in_the_reserved_hours(self) -> None:
        self.nas.calls.clear()
        with mock.patch.object(install.nas_run, "hands_off", lambda now: True):
            found = self.auto(stops="保留時段")
        self.assertEqual((found["steps"], self.nas.calls), ({"check": "fail"}, []))

    def test_a_failed_check_changes_nothing(self) -> None:
        self.nas.digest = "0" * 64
        self.nas.calls.clear()
        self.assertEqual(self.auto(stops="稽核版本不符")["steps"], {"check": "fail"})
        self.assertFalse([c for c in self.nas.calls if {"up", "stop", "run"} & set(c)])

    def failing_new(self, words: str, version: str = "") -> None:
        """Commands with these words fail while they are for this version."""
        marked = f"/code/{version or self.NEW}/"
        self.breaks = lambda command: marked in " ".join(command) and words in " ".join(command)

    def test_goes_back_by_itself(self) -> None:
        for words, extra in (("pull updater", ()), ("up -d", ()), ("snapshot --code-ref", ()),
                             ("status", ("drill",))):
            with self.subTest(words=words):
                self.failing_new(words)
                found = self.auto(*extra, stops="已自動回到原版本並驗證通過")
                self.assertEqual(found["steps"], {"check": "ok", "upgrade": "fail",
                                                  "rollback": "ok"})
                self.assertEqual((self.version(), found["now"]), (SHA, SHA))
                self.assertNotIn("service", found)
                self.assertFalse(self.nas.pending.exists())
                last = [" ".join(c) for c in self.nas.calls if " up " in " ".join(c)][-1]
                if words != "pull updater":
                    self.assertIn(f"/code/{SHA}/", last)  # the old one was started last
        self.breaks = None
        self.assertEqual(self.auto()["steps"]["upgrade"], "ok")

    def test_an_answer_nobody_expected_is_a_failure_too(self) -> None:
        for words in ("snapshot", "status"):
            for garbage in ("", "Warning: x", "[]", "{}", '{"release": null}'):
                with self.subTest(words=words, garbage=garbage):
                    self.garbage = garbage
                    self.garbles = lambda command: words in command and (
                        f"/code/{self.NEW}/" in " ".join(command))
                    found = self.auto(stops="已自動回到原版本並驗證通過")
                    self.assertEqual((found["steps"]["rollback"], self.version()), ("ok", SHA))
        self.garbage, self.garbles = "Warning: x", lambda command: "snapshot" in command
        found = self.auto(stops="更新服務已停止")  # the old version answers like that as well
        self.assertEqual((found["steps"]["rollback"], found["service"]), ("fail", "stopped"))
        self.assertEqual(self.nas.calls[-1][-2:], ["stop", "updater"])

    def test_failed_drill_ends_on_the_old_version(self) -> None:
        seen = []

        def second(command) -> bool:
            text = " ".join(command)
            seen.append(f"/code/{self.NEW}/" in text and " up " in text)
            return seen[-1] and sum(seen) == 2

        self.breaks = second
        found = self.auto("drill", stops="已自動回到原版本")
        self.assertEqual((found["steps"]["upgrade"], found["steps"]["drill"],
                          found["steps"]["rollback"], self.version()), ("ok", "fail", "ok", SHA))

    def test_harm_to_another_container_goes_back_too(self) -> None:
        def pause() -> None:
            self.nas.boxes["id1"][1] = "true"

        self.nas.while_away = pause
        found = self.auto(stops="已自動回到原版本")
        self.assertEqual((found["others"], found["steps"]["rollback"], self.version()),
                         ([0, 1, 0], "ok", SHA))

    def test_the_drill_is_compared_as_a_whole(self) -> None:
        ups = []

        def later() -> None:
            ups.append(1)
            if len(ups) == 2:  # as the previous version starts: the last installation is clean
                self.nas.boxes.pop("id2")

        self.nas.while_away = later
        found = self.auto("drill", stops="已自動回到原版本")
        self.assertEqual((found["others"], found["steps"]["drill"], self.version()),
                         ([1, 0, 0], "fail", SHA))
        self.nas.while_away = lambda: self.nas.boxes.update({f"new{len(self.nas.boxes)}": [
            "true", "false", "2000-01-02T00:00:00Z", ""]})
        found = self.auto("drill")
        self.assertEqual((found["others"], found["steps"]["drill"]), ([0, 0, 3], "ok"))  # of all three starts

    def test_failed_rollback_stops_the_updater_and_says_so(self) -> None:
        self.breaks = lambda command: "snapshot" in command
        found = self.auto(stops="更新服務已停止")
        self.assertEqual((found["steps"]["rollback"], found["service"]), ("fail", "stopped"))
        self.assertEqual(self.nas.calls[-1][-2:], ["stop", "updater"])
        self.assertTrue((self.root / "data" / "manifest.jsonl").exists())
        self.breaks = lambda command: {"snapshot", "stop"} & set(command)
        found = self.auto(stops="無法確認更新服務已停止")
        self.assertEqual(found["service"], "unknown")

    def test_an_interrupted_upgrade_is_repaired(self) -> None:
        self.quiet(self.nas.install)
        once = iter([True])
        self.breaks = lambda command: "snapshot" in command and next(once, False)
        self.assertEqual(self.auto()["steps"]["upgrade"], "ok")
        self.assertEqual(self.version(), self.NEW)

    def test_failed_sending_or_collecting_keeps_the_new_version(self) -> None:
        self.enable()
        self.breaks = lambda command: "publish" in command
        found = self.auto(stops="pretended")
        self.assertEqual((found["steps"]["publish"], self.version()), ("fail", self.NEW))
        self.assertNotIn("collect", found["steps"])
        self.breaks = lambda command: "status" in command and "publish" in str(self.nas.calls)
        self.nas.calls.clear()
        self.assertEqual(self.auto(stops="pretended")["steps"]["collect"], "fail")
        self.assertEqual(self.version(), self.NEW)

    def test_a_lost_connection_does_not_end_it(self) -> None:
        class Gone(io.StringIO):
            def write(self, *text):
                raise BrokenPipeError

            flush = write

        with mock.patch.object(install.sys, "stdout", install.Deaf(Gone())):
            self.nas.auto()
        self.assertEqual(self.version(), self.NEW)

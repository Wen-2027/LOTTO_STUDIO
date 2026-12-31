"""NAS installer without a pretended NAS (D-089).

What runs: the real code on real temporary folders and real copies of the shipped files (some
with a byte changed), files without any draw row, real programs of this machine, its real
accounts and clock. The rest are STATIC readings of install.py; they do not show how the
installer behaves with a real Docker, DSM or NAS, which stays unverified. No Docker answer,
DSM output, account list, log line, token or draw is made up.
"""
from __future__ import annotations

import ast
import base64
import contextlib
import hashlib
import io
import json
import os
import py_compile
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import numpy

ROOT = Path(__file__).resolve().parents[2]
NAS_DIR = ROOT / "deploy" / "nas"
for extra in (ROOT / "src", ROOT / "scripts", NAS_DIR):
    sys.path.insert(0, str(extra))

import data_cli  # noqa: E402
import install  # noqa: E402
import nas_run  # noqa: E402
import owner_pc  # noqa: E402

from lotto_studio.data import draws, fetch, lock, snapshot  # noqa: E402

TAIPEI = timezone(timedelta(hours=8))
SOURCE = (NAS_DIR / "install.py").read_text("utf-8")
TREE = ast.parse(SOURCE)


def every_minute() -> list[datetime]:
    """All 1440 minutes of the current Taipei day."""
    start = datetime.now(TAIPEI).replace(hour=0, minute=0, second=0, microsecond=0)
    return [start + timedelta(minutes=n) for n in range(24 * 60)]


def method(name: str) -> ast.FunctionDef:
    return next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == name)


def calls(node: ast.AST) -> list[str]:
    return [ast.unparse(n.func) for n in ast.walk(node) if isinstance(n, ast.Call)]


def constants(node: ast.AST) -> set:
    return {n.value for n in ast.walk(node) if isinstance(n, ast.Constant)}


def argument_lists(program: str) -> list[tuple[str, ast.List]]:
    """(method, list) of every command written as [program, ...] in install.py."""
    return [(f.name, n) for f in ast.walk(TREE) if isinstance(f, ast.FunctionDef)
            for n in ast.walk(f)
            if isinstance(n, ast.List) and n.elts and ast.unparse(n.elts[0]) == program]


def install_steps() -> list[tuple[str, str]]:
    steps = next(n.value for n in ast.walk(method("install")) if isinstance(n, ast.Assign)
                 and ast.unparse(n.targets[0]) == "steps")
    return [(pair.elts[0].value, ast.unparse(pair.elts[1])) for pair in steps.elts]


def head_commit() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout.strip()


def empty_data(folder: Path) -> Path:
    """The empty state: a table with its header and no row, its raw copy, an empty manifest."""
    header = (",".join(draws.CANONICAL) + "\n").encode()
    (folder / "raw").mkdir(parents=True)
    (folder / "raw" / f"{hashlib.sha256(header).hexdigest()}.bin").write_bytes(header)
    (folder / "canonical").mkdir()
    (folder / "canonical" / "draws_L.csv").write_bytes(header)
    (folder / "manifest.jsonl").write_bytes(b"")
    return folder


def said(work) -> str:
    with contextlib.redirect_stdout(io.StringIO()) as out, \
            contextlib.redirect_stderr(io.StringIO()):
        work()
    return out.getvalue()


class Folder(unittest.TestCase):
    """A new real folder where the shared folder would be; nothing in it is made up."""

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name).resolve()
        self.share = self.top / "share"
        self.share.mkdir()
        self.digest = nas_run.code_digest(ROOT)
        self.nas = install.Nas(self.share, ROOT, self.digest)

    def note(self) -> dict[str, str]:
        return {"sha": head_commit(), "digest": self.digest}

    def configure(self) -> dict[str, str]:
        """The settings the product itself writes for this commit."""
        values = self.nas.managed(self.note())
        self.nas.config.parent.mkdir(mode=0o700)
        self.nas.save(self.nas.config, values)
        return values

    def files(self) -> dict[str, bytes]:
        return {str(p.relative_to(self.share)): p.read_bytes() if p.is_file() else b""
                for p in self.share.rglob("*")}

    def stops(self, text: str, work) -> str:
        with self.assertRaisesRegex(install.Stop, text) as caught:
            said(work)
        return str(caught.exception)


class CheckTest(Folder):
    def test_changes_nothing_and_starts_nothing(self) -> None:
        """Static: what check() may call. Real: its settings fill every required variable."""
        check = method("check")
        written = ("mkdir", "write_text", "write_bytes", "save", "rename", "replace", "unlink",
                   "symlink_to", "chmod", "chown", "touch", "compose", "python", "cli")
        self.assertFalse([c for c in calls(check) if c.rpartition(".")[2] in written
                          and c not in ("sys.version.split",)])
        verbs = {n.elts[1].value for name, n in argument_lists("self.docker")
                 if name in ("check", "no_conflict")}
        self.assertEqual(verbs, {"info", "ps"})
        compose = (ROOT / install.COMPOSE_FILE).read_text("utf-8")
        required = set(re.findall(r"\$\{(\w+):\?\}", compose))
        managed = self.nas.managed(self.note())
        self.assertLessEqual(required, set(managed))
        self.assertEqual((managed["LOTTO_UID"], managed["LOTTO_GID"]), (str(install.ID),) * 2)
        self.assertEqual(self.files(), {})

    def test_refusals(self) -> None:
        """This machine is no NAS: the real check refuses before any command."""
        with mock.patch.object(self.nas, "run", wraps=self.nas.run) as run:
            self.stops("root|CPU|共用資料夾|時段", self.nas.check)
        run.assert_not_called()
        self.assertEqual(self.files(), {})

    def test_name_used_by_someone_else(self) -> None:
        """Static only."""
        guard = next(n for n in method("no_conflict").body if isinstance(n, ast.If))
        self.assertIn('startswith(f\'{self.root}/\')', ast.unparse(guard.test))
        self.assertIsInstance(guard.body[0], ast.Raise)
        self.assertIn("self.no_conflict", calls(method("check")))

    def test_changed_code_or_snapshot_list(self) -> None:
        """A real hand-over of this commit (with files without rows), then changed bytes."""
        sha = head_commit()
        said(lambda: owner_pc.prepare(self.share, sha, self.digest, None))
        code = self.share / "incoming" / "code"
        nas = install.Nas(self.share, code, self.digest)
        note = nas.handover()
        self.assertEqual((note["sha"], note["digest"]), (sha, self.digest))
        self.stops("尚未交付", lambda: nas.snapshot_source(note))
        for name in ("src/lotto_studio/data/lock.py", *nas_run.CODE_FILES):
            with self.subTest(name=name):
                old = (code / name).read_bytes()
                (code / name).write_bytes(old + b"#\n")
                self.stops("稽核版本不符", nas.handover)
                (code / name).write_bytes(old)
        said(lambda: owner_pc.prepare(self.share, sha, self.digest, empty_data(self.top / "data")))
        note = nas.handover()
        source, files = nas.snapshot_source(note)
        self.assertIn("manifest.jsonl", files)
        sums = source / "SHA256SUMS"
        sums.write_bytes(sums.read_bytes() * 2)
        self.stops("清單", lambda: nas.snapshot_source(note))
        self.assertLessEqual({"self.handover", "self.snapshot_source"}, set(calls(method("check"))))


class SharedSettingsTest(unittest.TestCase):
    """T-255: what more than one link of the chain needs is defined once, or compared."""

    def test_compose_defaults_are_those_of_nas_run(self) -> None:
        compose = (ROOT / nas_run.COMPOSE_FILE).read_text("utf-8")
        for name, value in (("LOTTO_DRAW_TIME", nas_run.DRAW_TIME),
                            ("LOTTO_DELAY_HOURS", nas_run.DELAY_HOURS)):
            self.assertIn(f'{name}: "${{{name}:-{value}}}"', compose)

    def test_the_words_both_ends_of_ssh_know_are_written_once(self) -> None:
        for literal in (nas_run.MARK, nas_run.RELEASE.pattern):
            found = [path.name for path in sorted(NAS_DIR.glob("*.py"))
                     for node in ast.walk(ast.parse(path.read_text("utf-8")))
                     if isinstance(node, ast.Constant) and node.value == literal]
            self.assertEqual(found, ["nas_run.py"])


class GuardTest(unittest.TestCase):
    def test_window_in_taipei_time(self) -> None:
        def refused(now: datetime, lead: int) -> bool:
            try:
                install.guard_time(lead, now.astimezone(timezone.utc))
            except install.Stop:
                return True
            return False

        for lead in (0, 30):
            with self.subTest(lead=lead):
                found = {n for n, now in enumerate(every_minute()) if refused(now, lead)}
                self.assertEqual(found, set(range(19 * 60 + 45 - lead, 20 * 60 + 15)))

    def test_hours_the_one_key_run_keeps_off(self) -> None:
        found = {n for n, now in enumerate(every_minute()) if nas_run.hands_off(now)}
        self.assertEqual(found, set(range(19 * 60 + 15, 20 * 60 + 15))
                         | set(range(15, 4 * 60 + 30)))

    def test_every_compose_command_is_guarded(self) -> None:
        """Static only: Compose is started in two places, each behind the time guard."""
        self.assertEqual({name for name, _ in argument_lists("self.compose_bin")},
                         {"compose", "check"})
        self.assertEqual(ast.unparse(method("compose").body[0]), "guard_time()")
        self.assertEqual(ast.unparse(method("check").body[0]), "guard_time(LEAD)")
        self.assertEqual(calls(method("python")).count("self.compose"), 1)
        self.assertIn("self.python", calls(method("cli")))


class InstallTest(Folder):
    def test_first_installation(self) -> None:
        """Static only: the order of the steps and every command install.py can write."""
        names = [name for name, _ in install_steps()]
        self.assertEqual(names, ["前置檢查", "記錄其他容器狀態", "放置程式碼", "寫入設定", "下載映像",
                                 "安裝並測試套件", "還原驗收資料", "啟動更新服務", "驗證",
                                 "確認其他容器未受影響"])
        self.assertEqual({n.elts[1].value for _, n in argument_lists("self.docker")},
                         {"info", "ps", "inspect", "rm"})
        asked = {n.args[1].value for n in ast.walk(TREE) if isinstance(n, ast.Call)
                 and ast.unparse(n.func) == "self.compose" and isinstance(n.args[1], ast.Constant)}
        self.assertEqual(asked, {"pull", "run", "up", "ps", "stop"})
        self.assertIn("[self.compose_bin, '-p', PROJECT,", ast.unparse(method("compose")))
        self.assertFalse(constants(TREE) & {"down", "kill", "prune", "rmi", "--remove-orphans",
                                            "--ports", "--service-ports", "-P"})

    def test_repeating_keeps_data_and_packages(self) -> None:
        """Real: with a data directory in place nothing is restored. Static: nothing is removed."""
        (self.share / "data").mkdir()
        (self.share / "data" / "manifest.jsonl").write_bytes(b"")
        before = self.files()
        with mock.patch.object(self.nas, "run", wraps=self.nas.run) as run:
            said(lambda: self.nas.restore_data(self.nas.config, self.note()))
        run.assert_not_called()
        self.assertEqual(self.files(), before)
        removed = {c for c in calls(TREE) if c.rpartition(".")[2] in
                   ("rmtree", "remove", "unlink", "rmdir", "removedirs")}
        self.assertEqual(removed, {"self.pending.unlink", "link.unlink", "work.rmdir"})
        setup = next(n for n in method("install_packages").body if isinstance(n, ast.If)
                     and "'setup'" in ast.unparse(n))
        self.assertEqual(ast.unparse(setup.test), "not done.exists()")

    def test_leftovers_of_an_interrupted_run_are_removed(self) -> None:
        """Static only."""
        body = ast.unparse(method("clear_leftovers"))
        for text in ("label=com.docker.compose.project={PROJECT}", "com.docker.compose.oneoff=True",
                     "('created', 'exited', 'dead')", "[self.docker, 'rm', box]"):
            self.assertIn(text, body)
        self.assertNotIn("'-f'", body)

    def test_rollback_of_the_first_version_only_stops_the_updater(self) -> None:
        """Real up to Compose, which is absent: without a previous version nothing is changed."""
        self.stops("尚未安裝", self.nas.rollback)
        self.configure()
        before = self.files()
        self.nas.compose_bin = ""
        with mock.patch.object(self.nas, "run", wraps=self.nas.run) as run:
            self.stops("指令無法完成|時段", self.nas.rollback)
        for call in run.call_args_list:
            self.assertEqual(call.args[0][-2:], ["stop", "updater"])
        self.assertEqual(self.files(), before)

    def test_a_failed_step_stops_and_can_be_repeated(self) -> None:
        """Real: the first step fails on this machine. The other steps are not run."""
        text = self.stops("「前置檢查」未完成", self.nas.install)
        self.assertIn("已完成：無", text)
        self.assertIn("更新服務尚未啟動，不需要 rollback", text)
        self.assertEqual(self.files(), {})

    def test_rollback_after_an_unfinished_installation(self) -> None:
        """What is said after each step's failure, with and without a version in use."""
        names = [name for name, _ in install_steps()]
        switch = names.index("啟動更新服務")
        for config, keeps in ((False, "更新服務尚未啟動，不需要 rollback"),
                              (True, "使用中的版本沒有變動，仍照常執行，不需要 rollback")):
            if config:
                self.configure()
            for name in names[:switch]:
                self.assertIn(keeps, self.nas.advice(name, False))
            self.assertIn("切換沒有完成", self.nas.advice(names[switch], False))
            self.assertIn("新版已啟用", self.nas.advice(names[-1], True))

    def test_every_answer_of_due_is_accepted(self) -> None:
        """Which code `due` returns depends on the day; an upgrade must work on each."""
        code = ast.parse((ROOT / "scripts" / "data_cli.py").read_text("utf-8"))
        due = next(f for f in code.body if getattr(f, "name", "") == "due_cmd")
        codes = {n.value for r in ast.walk(due) if isinstance(r, ast.Return)
                 for n in ast.walk(r.value) if isinstance(n, ast.Constant)
                 and type(n.value) is int}
        self.assertIn(nas_run.DAILY_USEFUL, codes)
        asked = [n for n in ast.walk(TREE) if isinstance(n, ast.Call)
                 and ast.unparse(n.func) == "self.cli" and "due" in constants(n)]
        self.assertEqual(len(asked), 1)
        self.assertIn(asked[0], list(ast.walk(method("verify"))))
        self.assertIn(("驗證", "self.verify"), install_steps())
        ok = next(k.value for k in asked[0].keywords if k.arg == "ok")
        accepted = {getattr(nas_run, n.attr) if isinstance(n, ast.Attribute) else n.value
                    for n in ok.elts}
        self.assertEqual(codes - accepted, set())

    def test_problems_after_the_start_are_reported(self) -> None:
        """Static only: what inspect() demands of the running container."""
        body = method("inspect")
        for text in ("執行中", "無連接埠", "非 root", "非特權", "只掛本資料夾"):
            self.assertIn(text, constants(body))
        refusal = next(n for n in body.body if isinstance(n, ast.If) and
                       ast.unparse(n.test) == "bad")
        self.assertIsInstance(refusal.body[0], ast.Raise)
        self.assertIn("self.inspect", calls(method("verify")))

    def test_harm_to_another_container_is_a_failure(self) -> None:
        """Static only: gone or disturbed fails, added does not; ours are not counted."""
        refusal = next(n for n in method("unchanged").body if isinstance(n, ast.If))
        self.assertEqual(ast.unparse(refusal.test), "gone or broken")
        self.assertIsInstance(refusal.body[0], ast.Raise)
        self.assertIn("c[4] != PROJECT", ast.unparse(method("others")))
        self.assertEqual([name for name, _ in install_steps()][-1], "確認其他容器未受影響")

    def test_others_that_cannot_be_read_stop_before_any_change(self) -> None:
        """Real: no docker to run. Static: they are read before the first change."""
        self.nas.docker = ""
        self.stops("指令無法完成|讀不到其他容器", self.nas.others)
        steps = [step for _, step in install_steps()]
        self.assertIn("self.others()", steps[1])
        self.assertIn("self.place_code", steps[2])
        self.assertEqual(self.files(), {})


@unittest.skipIf(os.name == "nt", "owners, modes and links of the NAS")
class LinkTest(unittest.TestCase):
    """Real copies of shipped files and real links; ``chown`` is the real one."""

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name).resolve()
        self.folder = self.top / "share" / "deps"
        (self.folder / "bin").mkdir(parents=True)
        shutil.copyfile(str(NAS_DIR / "nas_run.py"), str(self.folder / "bin" / "plain"))
        self.nas = install.Nas(self.top / "share", ROOT)

    def own(self) -> list:
        """As root to another number (a real change), else to our own."""
        user = install.ID if install.os.geteuid() == 0 else install.os.geteuid()
        if user != install.ID and os.getegid() != user:  # own() gives group = user number
            self.skipTest("needs root, or an account whose group number is its user number")

        def give_back() -> None:  # a root without CAP_DAC_OVERRIDE could not delete them
            for item in [self.folder, *self.folder.rglob("*")]:
                os.chown(str(item), 0, 0, follow_symlinks=False)

        if user == install.ID:
            self.addCleanup(give_back)
        with mock.patch.object(install.os, "chown", wraps=os.chown) as chown:
            self.nas.own(self.folder, user, 0o755, 0o755)
        for item in [self.folder, *self.folder.rglob("*")]:
            self.assertEqual(item.lstat().st_uid, user, item)
        return [(c.args[0], c.kwargs["follow_symlinks"]) for c in chown.call_args_list]

    def test_a_dangling_link_is_no_obstacle(self) -> None:
        (self.folder / "bin" / "python").symlink_to(self.top / "nowhere")
        self.assertEqual(len(self.own()), 4)
        self.assertEqual((self.folder / "bin" / "plain").stat().st_mode & 0o777, 0o755)

    def test_nothing_outside_the_folder_is_changed(self) -> None:
        outside = self.top / "outside"
        outside.mkdir()
        shutil.copyfile(str(NAS_DIR / "install.py"), str(outside / "file"))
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
    @unittest.skipIf(os.name == "nt", "a link")
    def test_only_files_the_digest_covers_are_deployed(self) -> None:
        """A really compiled module of this machine, its own .sh script and a real .pyc:
        nothing that could be run in place of a .py file is taken along."""
        compiled = next(Path(numpy.__file__).parent.rglob("*.so"))
        script = next(p for folder in ("/usr/bin", "/etc/profile.d", "/usr/share")
                      for p in sorted(Path(folder).rglob("*.sh"))
                      if p.is_file() and not p.is_symlink())
        with tempfile.TemporaryDirectory() as tmp:
            others = ["compose.yml", "backup_task.ps1", "README.md"]
            for name in ("install.py", *others):
                shutil.copyfile(str(NAS_DIR / name), str(Path(tmp, name)))
            for real in (compiled, script):
                shutil.copyfile(str(real), str(Path(tmp, real.name)))
                others.append(real.name)
            py_compile.compile(str(NAS_DIR / "install.py"), str(Path(tmp, "install.pyc")),
                               doraise=True)
            Path(tmp, "sub").mkdir()
            Path(tmp, "link.py").symlink_to("install.py")
            others += ["install.pyc", "link.py"]
            self.assertEqual(install.not_code(tmp, ["install.py", "sub", *others]), others)

    def test_files_in_the_folder_do_not_stand_in_for_modules(self) -> None:
        """Real: the two files load each other in a folder of their own. Static: by path only,
        and every written command runs them with -I. No file is planted."""
        self.assertNotIn("sys.path.insert", SOURCE)
        beside = {p.stem for p in NAS_DIR.glob("*.py")}
        imported = {a.name.partition(".")[0] for n in ast.walk(TREE)
                    if isinstance(n, ast.Import) for a in n.names}
        imported |= {n.module.partition(".")[0] for n in ast.walk(TREE)
                     if isinstance(n, ast.ImportFrom) and n.module}
        self.assertFalse(imported & beside)
        self.assertIn('with_name("nas_run.py")', SOURCE)
        written = owner_pc.REMOTE + owner_pc.PUBLISH_ON + (NAS_DIR / "README.md").read_text("utf-8")
        for options in re.findall(r"python3((?: -[A-Za-z]+)*) (?:\S*/)?(?:install|nas_run)\.py",
                                  written):
            self.assertIn("-I", options.split())
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("install.py", "nas_run.py"):
                shutil.copyfile(str(NAS_DIR / name), str(Path(tmp, name)))
            done = subprocess.run([sys.executable, "-I", "-B", str(Path(tmp, "install.py"))],
                                  stderr=subprocess.PIPE)
        self.assertEqual(done.returncode, 2)

    def test_real_run_reports_failure_and_hides_our_variables(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            nas = install.Nas(Path(tmp), ROOT)
            code = ("import os,sys;print([k for k in os.environ if k.startswith(('LOTTO_',"
                    "'COMPOSE_'))]);sys.exit(%d)")
            ours = {"LOTTO_ROOT": str(ROOT), "COMPOSE_PROJECT_NAME": install.PROJECT}
            with mock.patch.dict(install.os.environ, ours):
                self.assertEqual(nas.run([sys.executable, "-c", code % 0]).strip(), "[]")
                with self.assertRaisesRegex(install.Stop, "結束碼 7"):
                    nas.run([sys.executable, "-c", code % 7])
            with self.assertRaises(install.Stop):
                nas.run([str(Path(tmp, "absent"))])

    def test_compose_finds_docker_whatever_path_sudo_gives(self) -> None:
        """The interpreter stands where docker is: a child must find that folder's program."""
        with tempfile.TemporaryDirectory() as tmp:
            nas = install.Nas(Path(tmp), ROOT)
            nas.docker = sys.executable
            folder, name = os.path.split(sys.executable)
            code = ("import os,subprocess,sys;print(os.environ['PATH'].split(os.pathsep)[0]);"
                    "sys.stdout.flush();subprocess.run([sys.argv[1],'-c','print(1)'],check=True)")
            for environ in ({"PATH": tmp}, {}):
                with self.subTest(environ=environ), \
                        mock.patch.dict(install.os.environ, environ, clear=True):
                    shown = nas.run([sys.executable, "-c", code, name]).split()
                    self.assertEqual(shown, [folder, "1"])
            nas.docker = ""  # not found: the current folder must not be searched instead
            with mock.patch.dict(install.os.environ, {"PATH": tmp}, clear=True):
                shown = nas.run([sys.executable, "-c", "import os; print(os.environ['PATH'])"])
            self.assertEqual(shown.strip(), tmp)

    def test_unknown_command(self) -> None:
        digest = nas_run.code_digest(ROOT)
        with contextlib.redirect_stderr(io.StringIO()):
            for argv in ([], ["remove"], ["install"], ["install", "x"], ["check"], ["verify", "x"],
                         ["cli", "status"], ["install", digest, "x"], ["publish"],
                         ["publish-on", "x"], ["publish_on"], ["auto"], ["auto", "x"],
                         ["auto", digest, "x"], ["auto", "drill"]):
                with self.subTest(argv=argv):
                    self.assertEqual(install.main(argv), 2)

    def test_syntax_of_dsm_python(self) -> None:
        for name in ("install.py", "nas_run.py"):
            text = (ROOT / "deploy" / "nas" / name).read_text("utf-8")
            ast.parse(text, feature_version=(3, 8))


class PublishingTest(Folder):
    def test_publishing_on_and_off(self) -> None:
        """Real up to Compose, which is absent: off removes the settings and says what is left."""
        self.stops("尚未安裝", self.nas.publish_on)
        plain = self.configure()
        key = base64.b64encode(os.urandom(32)).decode()  # a really generated key
        self.nas.save(self.nas.config, {**plain, "LOTTO_BUNDLE_KEY": key})
        self.nas.compose_bin = ""
        text = self.stops("刪除寫入權杖", self.nas.publish_off)
        self.assertNotIn(key, text)
        if "時段" not in text:  # in the reserved half hour nothing at all is changed
            self.assertEqual(self.nas.settings(self.nas.config), plain)

    def test_a_mistyped_publish_setting_changes_nothing(self) -> None:
        """Real: without a terminal nothing is asked. Static: what the forms can let through."""
        self.configure()
        before = self.files()
        with open(os.devnull, encoding="utf-8") as closed, \
                mock.patch.object(install.sys, "stdin", closed):
            self.stops("ssh -t", self.nas.publish_on)
        self.assertEqual(self.files(), before)

        def alphabet(nodes) -> set:
            found: set = set()
            for op, value in nodes:
                if str(op) == "LITERAL":
                    found.add(chr(value))
                elif str(op) == "RANGE":
                    found |= {chr(n) for n in range(value[0], value[1] + 1)}
                elif str(op) == "IN":
                    found |= alphabet(value)
                elif str(op) == "MAX_REPEAT":
                    found |= alphabet(value[2])
                else:  # any character, a negation or a class: not limited
                    raise AssertionError(str(op))
            return found

        forms = {**install.PUBLISHING, **install.DEPLOYING}
        for name, (_, form) in forms.items():
            with self.subTest(name=name):
                allowed = alphabet(re._parser.parse(form))
                self.assertFalse(allowed & set("$#\"'\\` \t\r\n"))
        form = install.PUBLISHING["LOTTO_BUNDLE_KEY"][1]
        for size in (31, 32, 33):
            key = base64.b64encode(os.urandom(size)).decode()
            self.assertEqual(bool(re.fullmatch(form, key)), size == 32, size)

    def test_secrets_are_not_kept_where_others_can_read_them(self) -> None:
        """Static only: tried before asking and after storing; taken back if that fails."""
        body = method("ask_and_keep").body
        texts = [ast.unparse(n) for n in body]
        first = texts.index("self.root_only()")
        asked = next(i for i, n in enumerate(body) if isinstance(n, ast.For))
        self.assertLess(first, asked)
        guard = next(n for n in body[asked:] if isinstance(n, ast.Try))
        self.assertEqual(ast.unparse(guard.body[0]), "self.root_only()")
        self.assertEqual([ast.unparse(n) for n in guard.handlers[0].body],
                         ["self.publish_off()", "raise"])
        self.assertIn("self.root_only", calls(method("verify")))
        for name in ("LOTTO_STUDIO_BUNDLE_WRITE_TOKEN", "LOTTO_BUNDLE_KEY",
                     "LOTTO_STUDIO_DEPLOY_TOKEN"):
            self.assertFalse(name.endswith("REPO"))  # so it is asked without showing
        compose = (ROOT / install.COMPOSE_FILE).read_text("utf-8")
        for name in (*install.PUBLISHING, *install.DEPLOYING):
            self.assertIn(f"{name}: ${{{name}:-}}", compose)

    @unittest.skipIf(os.name == "nt", "accounts of the NAS")
    def test_every_account_but_root_is_known(self) -> None:
        """The real accounts of this machine, against what the system itself lists."""
        import pwd

        found = install.Nas.accounts()
        listed = {(p.pw_uid, p.pw_gid) for p in pwd.getpwall() if p.pw_uid}
        self.assertTrue(found)
        for uid, gid, groups in found:
            self.assertNotEqual(uid, 0)
            self.assertIn((uid, gid), listed)
            self.assertIn(gid, groups)

    @unittest.skipUnless(os.name != "nt" and os.geteuid() == 0, "other accounts need root")
    def test_reading_is_really_tried(self) -> None:
        """Tried as every real account of this machine; an ACL is not covered."""
        self.configure()
        for folder in (self.top, self.share):
            folder.chmod(0o755)
        before = (os.getresuid(), os.getresgid(), os.getgroups())
        self.nas.root_only()
        for mode in (0o750, 0o705):
            self.nas.config.parent.chmod(mode)
            self.stops("root 以外", self.nas.root_only)
        self.nas.config.parent.chmod(0o700)
        self.nas.root_only()
        self.assertEqual((os.getresuid(), os.getresgid(), os.getgroups()), before)


class DeployClosedTest(Folder):
    """deploy-on is closed until the signing key is separated (T-146)."""

    def test_deploy_on_is_refused_and_changes_nothing(self) -> None:
        """Real: before and after the product's own settings are written."""
        self.stops("deploy-on 已停用", self.nas.deploy_on)
        self.assertEqual(self.files(), {})
        self.configure()
        before = self.files()
        self.stops("publish-off", self.nas.deploy_on)
        self.assertEqual(self.files(), before)

    def test_publish_off_still_forgets_a_deployment_repository(self) -> None:
        """Real up to Compose, which is absent; the value is the real public repository."""
        plain = self.configure()
        self.nas.save(self.nas.config,
                      {**plain, "LOTTO_STUDIO_DEPLOY_REPO": "Wen-2027/LOTTO_STUDIO"})
        self.nas.compose_bin = ""
        text = self.stops("刪除寫入權杖", self.nas.publish_off)
        if "時段" not in text:  # in the reserved half hour nothing at all is changed
            self.assertEqual(self.nas.settings(self.nas.config), plain)


class InterruptedQuestionTest(Folder):
    """An input that ends or is interrupted at a question of publish-on (T-125)."""

    def test_every_question_goes_through_the_interruption_guard(self) -> None:
        """Static: input and getpass are only handed to typed(), never called by themselves."""
        inside = {id(n) for n in ast.walk(method("typed"))}
        direct = [ast.unparse(n) for n in ast.walk(TREE)
                  if isinstance(n, ast.Call) and id(n) not in inside
                  and ast.unparse(n.func) in ("input", "getpass.getpass", "ask")]
        self.assertEqual(direct, [])
        self.assertIn("typed", calls(method("ask_and_keep")))

    def test_an_input_at_its_end_is_a_stop(self) -> None:
        """Real: the product's input() on an input with nothing to read."""
        with open(os.devnull, encoding="utf-8") as closed, \
                mock.patch.object(install.sys, "stdin", closed):
            self.stops("輸入中斷", lambda: install.typed(input, ""))

    @unittest.skipUnless(os.name != "nt" and os.geteuid() == 0, "publish-on needs root")
    def test_the_real_program_on_a_terminal_stops_without_a_traceback(self) -> None:
        """A real hand-over and settings, a real terminal, Ctrl+D and Ctrl+C typed on it, at
        the shown question and at the hidden one. Not tried: ssh, sudo and the NAS."""
        said(lambda: owner_pc.prepare(self.share, head_commit(), self.digest, None))
        self.configure()
        tool = self.share / "incoming" / "code" / "deploy" / "nas" / "install.py"
        before = self.files()
        repo = b"Wen-2027/LOTTO_STUDIO\r"  # the real repository; nothing is stored or sent
        for answers in ((), (repo,)):
            for key in (b"\x04", b"\x03"):
                with self.subTest(answered=len(answers), key=key):
                    code, shown = self.on_a_terminal(tool, answers, key)
                    self.assertEqual(code, 1, shown)
                    self.assertIn("停止：輸入中斷，沒有變更任何設定", shown)
                    self.assertNotIn("Traceback", shown)
                    self.assertEqual(self.files(), before)

    def on_a_terminal(self, tool: Path, answers: tuple, key: bytes) -> tuple[int, str]:
        import fcntl
        import pty
        import signal
        import termios

        def own_terminal() -> None:
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)  # so getpass and Ctrl+C reach this one
            signal.signal(signal.SIGINT, signal.SIG_DFL)  # a background runner ignores it

        ours, theirs = pty.openpty()
        self.addCleanup(os.close, ours)
        self.addCleanup(os.close, theirs)
        child = subprocess.Popen(
            [sys.executable, "-I", "-B", "-X", "utf8", str(tool), "publish-on"], stdin=theirs,
            stdout=theirs, stderr=theirs, start_new_session=True, preexec_fn=own_terminal)
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        shown = bytearray()
        end = time.monotonic() + 120

        def read_until(done) -> None:
            while not done():
                self.assertLess(time.monotonic(), end, shown.decode("utf-8", "replace"))
                if select.select([ours], [], [], 0.05)[0]:
                    shown.extend(os.read(ours, 4096))

        for number, text in enumerate((*answers, key), 1):
            read_until(lambda: shown.count("：".encode()) >= number)
            if number == 2:  # hidden: getpass drops what is typed before it has turned echo off
                read_until(lambda: not termios.tcgetattr(theirs)[3] & termios.ECHO)
            time.sleep(0.5)  # the question is shown just before the answer is read
            os.write(ours, text)
        read_until(lambda: child.poll() is not None)
        while select.select([ours], [], [], 0.05)[0]:
            shown.extend(os.read(ours, 4096))
        return child.returncode, shown.decode("utf-8", "replace")


class AutoTest(Folder):
    """What of install.py auto shows without a NAS."""

    def test_the_command_of_the_task(self) -> None:
        """The task's command is the documented one; DSM output is not imitated."""
        documented = re.search(r"代表這個前綴：\n\n```bash\nsudo (.+)\n",
                               (ROOT / "deploy/nas/README.md").read_text("utf-8"))[1]
        self.assertEqual(install.WATCH, f"{documented} status")

    @unittest.skipIf(Path(install.SCHEDULER).exists(), "this is a DSM machine")
    def test_other_answers_of_dsm(self) -> None:
        """Real: a machine without DSM's program. No answer of DSM is read."""
        task = self.nas.task()
        self.assertEqual(task, "no_answer")
        self.assertEqual(self.nas.monitored(task), "no_answer")

    @unittest.skipIf(Path(install.SCHEDULER).exists(), "this is a DSM machine")
    def test_the_command_of_the_task_is_run_again(self) -> None:
        """Real: the command cannot succeed here, and that is not counted as a run."""
        self.assertEqual(self.nas.watched(self.nas.task()), ["unread", "fail"])

    def test_a_failed_check_changes_nothing(self) -> None:
        """Real: nothing is installed here."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaisesRegex(install.Stop, "尚未安裝|時段"):
            self.nas.auto("drill")
        last = out.getvalue().splitlines()[-1]
        self.assertTrue(last.startswith(install.MARK))
        self.assertEqual(json.loads(last[len(install.MARK):]), {"steps": {"check": "fail"}})
        self.assertEqual(self.files(), {})

    def test_nothing_starts_in_the_reserved_hours(self) -> None:
        """Static only: asked before anything else is."""
        first = method("ready").body[0]
        self.assertEqual(ast.unparse(first.test), "nas_run.hands_off(datetime.now(timezone.utc))")
        self.assertIsInstance(first.body[0], ast.Raise)
        self.assertIn("self.stage('check', self.ready)", ast.unparse(method("auto").body[-1].body[0]))

    def test_goes_back_by_itself(self) -> None:
        """Static only: a failed upgrade or drill goes back; the report line is always sent."""
        outer = method("auto").body[-1]
        inner = next(n for n in outer.body if isinstance(n, ast.Try))
        self.assertEqual([ast.unparse(n).split("(")[1].split(",")[0] for n in outer.body
                          if isinstance(n, ast.Expr)], ["'check'", "'publish'", "'collect'"])
        self.assertEqual(ast.unparse(inner.handlers[0].type), "(Stop, OSError)")
        handled = [ast.unparse(n) for n in inner.handlers[0].body]
        self.assertEqual(handled[1], "self.stage('rollback', self.go_back)")
        self.assertIsInstance(inner.handlers[0].body[-1], ast.Raise)
        self.assertIn("print(MARK + json.dumps(self.facts)", ast.unparse(outer.finalbody[0]))

    def test_failed_rollback_stops_the_updater_and_says_so(self) -> None:
        """Static only."""
        handler = next(n for n in method("go_back").body if isinstance(n, ast.Try)).handlers[0]
        self.assertEqual(ast.unparse(handler.type), "Exception")
        text = ast.unparse(handler)
        self.assertLess(text.index("self.facts['service'] = 'unknown'"),
                        text.index("self.compose(self.config, 'stop', 'updater')"))
        self.assertLess(text.index("self.compose(self.config, 'stop', 'updater')"),
                        text.index("self.facts['service'] = 'stopped'"))
        self.assertIn("無法確認更新服務已停止", text)

    def test_failed_sending_or_collecting_keeps_the_new_version(self) -> None:
        """Static only: neither step is inside what goes back."""
        inner = next(n for n in method("auto").body[-1].body if isinstance(n, ast.Try))
        self.assertFalse(constants(inner) & {"publish", "collect"})
        for name in ("send_again", "collect"):
            self.assertFalse(set(calls(method(name))) & {"self.rollback", "self.go_back",
                                                        "self.install"})

    def test_publishing_stays_off(self) -> None:
        """Real: the settings the product writes send nothing."""
        self.configure()
        with mock.patch.object(self.nas, "run", wraps=self.nas.run) as run:
            said(lambda: self.assertEqual(self.nas.send_again(), "off"))
        run.assert_not_called()

    def test_a_damaged_daily_file_is_named_with_the_way_out(self) -> None:
        """The real message of the real verify for a header without its last column, read with
        the pattern verify() uses. No row and no DSM or Docker output is involved."""
        data = empty_data(self.top / "data")
        (data / "daily").mkdir()
        header = ",".join(draws.CANONICAL[:-1]) + "\n"
        (data / "daily" / "draws_L.csv").write_bytes(header.encode())
        release = snapshot.create(data, head_commit())["path"]
        with self.assertRaises(install.Stop) as caught:
            self.nas.run([sys.executable, "-I", "-B", str(ROOT / "scripts" / "data_cli.py"),
                          "--data-dir", str(data), "verify", "--snapshot", release])
        pattern = next(n.args[0].value for n in ast.walk(method("verify"))
                       if isinstance(n, ast.Call) and ast.unparse(n.func) == "re.findall")
        self.assertEqual(re.findall(pattern, str(caught.exception)), ["draws_L"])
        self.assertIn("sudo mv", ast.unparse(method("verify")))

    def test_the_site_and_status_of_a_failure(self) -> None:
        """One real log entry (an update refused by the lock): no site, no HTTP status."""
        data = self.top / "data"
        with lock.data_lock(data), mock.patch.object(data_cli, "Fetcher",
                                                     side_effect=AssertionError) as fetcher:
            said(lambda: data_cli.main(["--data-dir", str(data), "--lock-timeout", "0", "update"]))
        fetcher.assert_not_called()
        entry = json.loads((data / "update_log.jsonl").read_text("utf-8"))
        self.assertEqual(install.outcome(entry), [entry["at"], entry["status"], None, None])
        self.assertEqual(set(install.SITES), fetch.ALLOWED_HOSTS)

    @unittest.skipIf(os.name == "nt", "a broken pipe")
    def test_a_lost_connection_does_not_end_it(self) -> None:
        """Real: a pipe nobody reads any more. auto() as a whole is not run."""
        read, write = os.pipe()
        os.close(read)
        stream = os.fdopen(write, "w", buffering=1, encoding="utf-8")

        def close() -> None:
            with contextlib.suppress(OSError):
                stream.close()

        self.addCleanup(close)
        deaf = install.Deaf(stream)
        self.assertEqual(deaf.write(install.MARK + "\n"), len(install.MARK) + 1)
        deaf.flush()
        self.assertIn("sys.stdout = Deaf(sys.stdout)", ast.unparse(method("main")))


if __name__ == "__main__":
    unittest.main()

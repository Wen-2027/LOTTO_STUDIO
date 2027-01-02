"""The repository gate on real files of this repository and altered copies of them (D-089).

No file name, secret, task record, comment or repository is made up; the checks that needed
them are preserved, not run, under the pending register.
"""
from __future__ import annotations

import ast
import contextlib
import io
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import check_repo  # noqa: E402


class GateTest(unittest.TestCase):
    def test_the_real_settings_file_and_a_weakened_copy(self) -> None:
        text = (ROOT / ".claude" / "settings.json").read_text("utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".claude" / "settings.json"
            path.parent.mkdir()
            path.write_text(text, "utf-8")
            self.assertEqual(check_repo.check_settings(Path(tmp)), [])
            for name in sorted(check_repo.REQUIRED_DENY):
                with self.subTest(removed=name):
                    path.write_text(text.replace(f'"{name}"', '""'), "utf-8")
                    self.assertTrue(check_repo.check_settings(Path(tmp)))
            path.write_text(re.sub(r'("sessionUrl"\s*:\s*)false', r"\1true", text), "utf-8")
            self.assertTrue(check_repo.check_settings(Path(tmp)))


class TaskRecordTest(unittest.TestCase):
    def test_the_real_record_is_consistent_and_no_task_can_vanish(self) -> None:
        text = (ROOT / "CHECKPOINT.md").read_text(encoding="utf-8")
        self.assertEqual(check_repo.check_tasks(text)[0], [])
        last = int(check_repo.LAST_TASK.search(text)[1])
        head, tail = text.split("## 已完成", 1)
        # Every number, so that a done line's first, middle and last entry are all tried.
        for task in (f"T-{number:02d}" for number in range(1, last + 1)):
            row = re.search(rf"(?m)^\| {task} \|.*\n", head)  # not done yet: it has a table row
            # A finished one is taken out of its table line, not out of the prose around it.
            cut = (text.replace(row[0], "", 1) if row else head + "## 已完成"
                   + re.sub(rf"(?m)^(\|.*?)、?{task}(?!\d)", r"\1", tail, count=1))
            with self.subTest(task=task):
                self.assertNotEqual(cut, text)
                self.assertIn(f"{task}: missing", "\n".join(check_repo.check_tasks(cut)[0]))


class PendingChecksTest(unittest.TestCase):
    """The register and the freeze table (D-089)."""

    def test_this_repository_is_consistent_and_the_runner_finds_no_original(self) -> None:
        self.assertEqual(check_repo.check_pending(ROOT), [])
        self.assertEqual(list((ROOT / check_repo.PENDING).rglob("test*.py")), [])

    def test_an_altered_copy_of_the_real_files_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in (check_repo.PENDING, "tests/unit"):
                shutil.copytree(ROOT / folder, root / folder,
                                ignore=shutil.ignore_patterns("__pycache__"))
            table = (ROOT / check_repo.PENDING / "FREEZE.md").read_text("utf-8")
            frozen = [row[1] for row in check_repo.FREEZE_ROW.finditer(table)]
            for name in frozen:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, root / name)
            self.assertEqual(check_repo.check_pending(root), [])

            def refused(path: Path, content: bytes | None, words: str) -> None:
                kept = path.read_bytes() if path.exists() else None
                path.unlink() if content is None else path.write_bytes(content)
                self.assertIn(words, "\n".join(check_repo.check_pending(root)))
                path.unlink(missing_ok=True) if kept is None else path.write_bytes(kept)

            product = root / next(n for n in frozen if n.startswith("src/") and n.endswith(".py")
                                  and (root / n).stat().st_size)
            original = root / next(n for n in frozen if n.startswith(check_repo.PENDING))
            refused(product, product.read_bytes() + b"\n", "frozen file changed")
            refused(original, None, "frozen file is missing")
            refused(original.with_name(original.name.removeprefix(check_repo.ORIGINAL)),
                    original.read_bytes(), "only frozen_")
            register = root / check_repo.PENDING / "CHECKS_engine.md"
            text = register.read_text("utf-8")
            line = re.search(r"(?m)^- .*\n", text)[0]
            refused(register, text.replace(line, "", 1).encode(), "listed exactly once")
            readme = root / check_repo.PENDING / "README.md"
            text = readme.read_text("utf-8")
            row = next(line for line in text.splitlines(True)
                       if check_repo.FILE_ROW.fullmatch(line.rstrip("\n")))
            found = check_repo.FILE_ROW.fullmatch(row.rstrip("\n"))
            name, as_is, part = found[1], found[3], found[4]
            moved = row.replace(f"| {as_is} | {part} |", f"| {int(as_is) + 1} | {int(part) - 1} |")
            self.assertNotEqual(moved, row)
            for altered in (moved, "", row + row):  # other numbers, no row, the row twice
                words = "two rows" if altered == row + row else f"per-file row of {name}"
                refused(readme, text.replace(row, altered, 1).encode(), words)
            total = next(line for line in text.splitlines()
                         if line.startswith(f"| {check_repo.TOTAL} |"))
            refused(readme, text.replace(total, total.replace("|", "| 1", 2), 1).encode(),
                    "totals by scope")
            unrun = check_repo.UNRUN.search(text)[0]
            refused(readme, text.replace(unrun, unrun.replace("合計 ", "合計 1"), 1).encode(),
                    "differs from the register")
            register = root / check_repo.PENDING / "CHECKS_engine.md"
            text = register.read_text("utf-8")
            heading = re.search(r"(?m)^### 未驗：.*$", text)[0]
            refused(register, text.replace(heading, "### " + heading[7:], 1).encode(),
                    "no known heading")
            # T-133: 「同一檢查原樣」 with a → is compared too, body by body
            unit = root / "tests" / "unit" / "test_ui_beta.py"
            text = unit.read_text("utf-8")
            line = re.search(r"(?m)^    def test_app_never_connects.*\n", text)[0]
            refused(unit, text.replace(line, line + "        pass\n", 1).encode(),
                    "not the same check")
            register = root / check_repo.PENDING / "CHECKS_ui.md"
            text = register.read_text("utf-8")
            name = "StatusNoticeTest.test_notice_and_statement_come_before_the_controls"
            first = "- OfflineTest.test_app_never_connects"
            # its page was renamed (D-109): calling it the same check again is refused
            back = text.replace(f"- {name}\n", "", 1).replace(
                first, f"- {name} → `test_ui_beta.py::{name}`\n{first}", 1)
            self.assertEqual(back.count(name), 2)
            refused(register, back.encode(), f"{name} is called replaced")
            self.assertEqual(check_repo.check_pending(root), [])


class GeneratedBlockTest(unittest.TestCase):
    """L-A00 8295388183, on the real CHECKPOINT.md and altered copies of it (D-089)."""
    text = (ROOT / "CHECKPOINT.md").read_text(encoding="utf-8")

    def test_a_change_inside_the_block_is_seen_and_one_outside_is_not(self) -> None:
        found = check_repo.GENERATED.search(self.text)
        self.assertIsNotNone(found)
        shorter = "\n".join(found[0].split("\n")[:2] + found[0].split("\n")[3:])
        self.assertTrue(check_repo.block_changed(self.text, self.text.replace(found[0], shorter)))
        self.assertTrue(check_repo.block_changed(self.text, self.text.replace(found[0], "")))
        outside = self.text.replace(found[0], "").split("\n", 1)[1]
        self.assertFalse(check_repo.block_changed(self.text, outside + found[0]))

    def test_an_unknown_base_is_a_problem_not_a_pass(self) -> None:
        self.assertIn("cannot be compared", check_repo.block_problem(ROOT, "0" * 40))
        self.assertEqual(check_repo.block_problem(ROOT, "HEAD"), "")

    def test_the_command_ci_runs_fails_and_passes(self) -> None:
        for base, code in (("0" * 40, 1), ("HEAD", 0)):
            with self.subTest(base=base):
                done = subprocess.run([sys.executable, str(ROOT / "tools" / "check_repo.py"),
                                       "--block", base], capture_output=True, timeout=120)
                self.assertEqual(done.returncode, code)

    def test_the_hook_refuses_an_old_block_and_allows_the_one_being_merged(self) -> None:
        """A copy of this repository and a real status commit of next (2e4498c)."""
        old = "2e4498cdac729eaa6c4934673016aa9dc07a1bcb"
        with tempfile.TemporaryDirectory() as tmp:
            def git(*command: str, where: str = tmp) -> str:
                return subprocess.run(("git", "-C", where, *command), check=True, timeout=120,
                                      capture_output=True, encoding="utf-8").stdout
            git("clone", "-q", "--shared", str(ROOT), tmp, where=str(ROOT))
            git("checkout", "-q", "-b", "claude/t08-copy")
            git("update-ref", "refs/remotes/origin/next", "HEAD")
            git("remote", "set-url", "origin", ".")  # a passing hook may not reach the network
            (Path(tmp) / "CHECKPOINT.md").write_text(git("show", f"{old}:CHECKPOINT.md"), "utf-8")
            git("add", "CHECKPOINT.md")
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                self.assertEqual(check_repo.check_lease(Path(tmp)), 1)
            self.assertIn("was changed on this branch", printed.getvalue())
            (Path(tmp) / ".git" / "MERGE_HEAD").write_text(old + "\n", "utf-8")
            self.assertEqual(check_repo.block_problem(Path(tmp), "origin/next", staged=True), "")

    def test_a_new_task_on_a_branch_merges_with_a_status_push(self) -> None:
        """A branch that adds a task edits the work lines below; pull request 401's kind."""
        second = check_repo.check_tasks(self.text)[1].split("\n\n")[1]
        ours = self.text.replace("\n施工線", "\n施工線 ", 1)
        theirs = self.text.replace(second, second.replace("READY ", "READY 1", 1))
        for base, code in ((self.text, 0), (self.text.replace(f"{second}\n\n", f"{second}\n"), 1)):
            with self.subTest(expected=code), tempfile.TemporaryDirectory() as tmp:
                sides = [t if code == 0 else t.replace("\n\n施工線", "\n施工線")
                         for t in (ours, base, theirs)]
                for name, text in zip(("ours", "base", "theirs"), sides):
                    (Path(tmp) / name).write_text(text, "utf-8")
                done = subprocess.run(["git", "merge-file", "-p", "ours", "base", "theirs"],
                                      cwd=tmp, capture_output=True, timeout=120)
                self.assertEqual(done.returncode, code)

    def test_counts_and_claims_changed_on_two_sides_merge_cleanly(self) -> None:
        first, second = check_repo.check_tasks(self.text)[1].split("\n\n")
        self.assertIn(f"\n{first}\n\n{second}\n\n施工線", self.text)
        ours = first.replace("DONE ", "DONE 1", 1)
        theirs = second.replace("READY ", "READY 1", 1)
        for gap, code in (("\n\n", 0), ("\n", 1)):  # adjacent lines would still conflict
            with self.subTest(gap=gap), tempfile.TemporaryDirectory() as tmp:
                base = self.text.replace(f"{first}\n\n{second}", first + gap + second)
                for name, text in (("base", base), ("ours", base.replace(first, ours)),
                                   ("theirs", base.replace(second, theirs))):
                    (Path(tmp) / name).write_text(text, "utf-8")
                done = subprocess.run(["git", "merge-file", "-p", "ours", "base", "theirs"],
                                      cwd=tmp, capture_output=True, timeout=120)
                self.assertEqual(done.returncode, code)


class CiWorkflowTest(unittest.TestCase):
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    def test_only_documents_no_unit_test_names_skip_the_tests(self) -> None:
        """Static (T-164). A test that starts to read a listed document makes this fail; one
        that reads it without writing its file name (a glob) is not seen here."""
        parts = re.findall(r"(?m)^ +unread\+?='([^']+)'$", self.text)
        listed = [name.replace("\\.", ".") for name in "".join(parts).split("|")]
        self.assertIn('''! printf '%s\\n' "$changed" | grep -qvxE "$unread"; then run=false''',
                      self.text)
        self.assertEqual(self.text.count("run=false"), 2)  # this one and the audited push
        tests = "".join(path.read_text("utf-8") for path in (ROOT / "tests").rglob("*.py")
                        if path.parent.name == "unit")
        for name in listed:
            with self.subTest(document=name):
                self.assertTrue(name.endswith(".md") and (ROOT / name).is_file())
                self.assertFalse(name.startswith("tests/"))  # the register is read by pattern
                self.assertNotIn(name.rsplit("/", 1)[-1], tests)

    def test_checkout_keeps_full_history_of_the_reviewed_head(self) -> None:
        # A shallow checkout would hide older commit messages from scan_messages.
        step = re.search(r"- uses: actions/checkout@.*?(?=\n {6}- |\Z)", self.text, re.DOTALL)
        self.assertIsNotNone(step)
        for line in ("fetch-depth: 0", "persist-credentials: false",
                     "ref: ${{ github.event.pull_request.head.sha || github.sha }}"):
            with self.subTest(line=line):
                self.assertRegex(step.group(0), r"(?m)^ +" + re.escape(line) + "$")

    def test_a_pull_request_into_next_is_checked_for_the_generated_block(self) -> None:
        self.assertIn("if: github.event_name == 'pull_request' && github.base_ref == 'next'",
                      self.text)
        self.assertIn('run: python3 tools/check_repo.py --block "$BASE"', self.text)

    def test_install_verifies_hashes(self) -> None:
        installs = re.findall(r"(?m)^.*\bpip install\b.*$", self.text)
        self.assertTrue(installs)
        for line in installs:
            with self.subTest(line=line):
                self.assertIn("--require-hashes -r requirements.txt", line)

    def test_actions_are_pinned_to_full_commit_sha(self) -> None:
        uses = re.findall(r"uses:\s*(\S+)", self.text)
        self.assertTrue(uses)
        for action in uses:
            with self.subTest(action=action):
                self.assertRegex(action, r"@[0-9a-f]{40}$")

    def test_every_workflow_file_pins_its_actions(self) -> None:
        # The deploy template too: its copy runs with write access to the deployment repository.
        files = [*(ROOT / ".github" / "workflows").glob("*.y*ml"),
                 ROOT / "deploy" / "cloud" / "sync-app.yml"]
        for path in files:
            uses = re.findall(r"(?m)^[ \t-]*uses:\s*(\S+)", path.read_text("utf-8"))
            self.assertTrue(uses, path.name)
            for action in uses:
                with self.subTest(file=path.name, action=action):
                    self.assertRegex(action, r"@[0-9a-f]{40}$")


class LockTest(unittest.TestCase):
    entries = [
        line for line in (ROOT / "requirements.txt").read_text(encoding="utf-8")
        .replace("\\\n", " ").splitlines()
        if line and not line.startswith("#")
    ]
    lines = [entry.split(" --hash=")[0].rstrip() for entry in entries]

    def test_every_requirement_is_an_exact_pin(self) -> None:
        for line in self.lines:
            with self.subTest(line=line):
                self.assertRegex(line, r"^[A-Za-z0-9._-]+==[0-9][0-9A-Za-z.+]*( ; .+)?$")

    def test_every_requirement_has_only_sha256_hashes(self) -> None:
        self.assertTrue(self.entries)
        for entry, line in zip(self.entries, self.lines):
            with self.subTest(line=line):
                self.assertRegex(entry[len(line):], r"^( +--hash=sha256:[0-9a-f]{64})+ *$")

    def test_every_imported_package_is_a_direct_requirement(self) -> None:
        """T-284. Static. A package that is only listed as indirect may go with an update of
        what brought it in. The names of the five packages are also their import names."""
        text = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        direct = set(re.findall(r"^([A-Za-z0-9._-]+)==", text.split("# 間接相依")[0], re.M))
        shipped = [p for folder in ("src", "scripts", "deploy", "tools")
                   for p in sorted((ROOT / folder).rglob("*.py"))] + [ROOT / "streamlit_app.py"]
        own = {p.stem for p in shipped} | {"lotto_studio"}
        imported = set()
        for path in shipped:
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                         else [node.module] if isinstance(node, ast.ImportFrom)
                         and not node.level else [])
                imported |= {name.partition(".")[0] for name in names}
        self.assertEqual(imported - own - sys.stdlib_module_names, direct)

    def test_lock_covers_installed_dependency_closure(self) -> None:
        try:
            from packaging.requirements import Requirement
            from packaging.utils import canonicalize_name
        except ImportError:
            self.skipTest("requirements.txt is not installed")
        pins = {canonicalize_name(r.name): r for r in map(Requirement, self.lines)}
        todo = [(name, frozenset()) for name in
                ("cryptography", "numpy", "pandas", "streamlit")]
        seen = set()
        while todo:
            name, extras = todo.pop()
            if (name, extras) in seen:
                continue
            seen.add((name, extras))
            self.assertIn(name, pins)
            try:
                dist = metadata.distribution(name)
            except metadata.PackageNotFoundError:
                self.skipTest(f"{name} is not installed")
            self.assertTrue(pins[name].specifier.contains(dist.version), f"{name} {dist.version}")
            for req in map(Requirement, dist.requires or []):
                if req.marker is None or any(req.marker.evaluate({"extra": e}) for e in {"", *extras}):
                    todo.append((canonicalize_name(req.name), frozenset(req.extras)))

    def test_lock_has_no_unused_pin_and_covers_windows(self) -> None:
        # The Owner's PC installs the same lock on Windows; CI only installs it on Linux.
        try:
            from packaging.requirements import Requirement
            from packaging.utils import canonicalize_name
        except ImportError:
            self.skipTest("requirements.txt is not installed")
        python = {"python_version": "3.12", "python_full_version": "3.12.0"}
        targets = (python, {**python, "sys_platform": "win32", "platform_system": "Windows",
                            "os_name": "nt"})
        pins = {canonicalize_name(r.name): r for r in map(Requirement, self.lines)}
        todo = [(name, frozenset()) for name in
                ("cryptography", "numpy", "pandas", "streamlit")]
        seen = set()
        while todo:
            name, extras = todo.pop()
            if (name, extras) in seen:
                continue
            seen.add((name, extras))
            self.assertIn(name, pins)
            try:
                dist = metadata.distribution(name)
            except metadata.PackageNotFoundError:
                if pins[name].marker and not pins[name].marker.evaluate():
                    continue  # pinned for another platform only
                self.skipTest(f"{name} is not installed")
            for req in map(Requirement, dist.requires or []):
                if req.marker is None or any(req.marker.evaluate({**target, "extra": e})
                                             for target in targets for e in {"", *extras}):
                    todo.append((canonicalize_name(req.name), frozenset(req.extras)))
        self.assertEqual(sorted(set(pins) - {name for name, _ in seen}), [])

    def test_nothing_reaches_pillow_imagemath(self) -> None:
        """Static (T-108): CVE-2026-137940 needs PIL.ImageMath, and no fixed Pillow was
        published on 2026-12-28. Neither this repository nor a locked package names it."""
        try:
            from packaging.requirements import Requirement
        except ImportError:
            self.skipTest("requirements.txt is not installed")
        files = [ROOT / "streamlit_app.py", *(path for folder in ("src", "scripts", "deploy", "tools")
                                              for path in (ROOT / folder).rglob("*.py"))]
        for pin in map(Requirement, self.lines):
            try:
                dist = metadata.distribution(pin.name)
            except metadata.PackageNotFoundError:
                if pin.marker and not pin.marker.evaluate():
                    continue
                self.skipTest(f"{pin.name} is not installed")
            files += [Path(dist.locate_file(name)) for name in dist.files or []
                      if name.suffix == ".py" and name.as_posix() != "PIL/ImageMath.py"]
        self.assertEqual([str(path) for path in files if b"ImageMath" in path.read_bytes()], [])


if __name__ == "__main__":
    unittest.main()

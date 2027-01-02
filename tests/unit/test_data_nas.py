"""NAS data handling that needs no fabricated input (D-089).

Real locks and processes on temporary directories, a snapshot of a data file without any
row (and a change to that real snapshot), and static reads of the shipped files. No fake
Windows module, subprocess result, settings value or row is made up.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from importlib import metadata
from pathlib import Path
from unittest import mock

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts", "deploy/nas"):
    sys.path.insert(0, str(ROOT / extra))

import data_cli  # noqa: E402
import nas_run  # noqa: E402
import owner_report  # noqa: E402

from lotto_studio.data import (  # noqa: E402
    daily, draws, githubstore, lock, routine, snapshot, store)


def quiet(*argv: str) -> int:
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return data_cli.main(list(argv))


class LockTest(unittest.TestCase):
    def test_second_holder_times_out_then_succeeds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with lock.data_lock(Path(tmp)):
                with self.assertRaisesRegex(lock.LockTimeout, "pid"):
                    with lock.data_lock(Path(tmp), timeout=0):
                        pass
            with lock.data_lock(Path(tmp), timeout=0):
                pass

    def test_killed_holder_leaves_no_stale_lock(self) -> None:
        code = ("import sys,time;sys.path.insert(0,sys.argv[1]);from pathlib import Path;"
                "from lotto_studio.data.lock import data_lock\n"
                "with data_lock(Path(sys.argv[2])):\n print('held',flush=True); time.sleep(60)")
        with tempfile.TemporaryDirectory() as tmp:
            holder = subprocess.Popen([sys.executable, "-c", code, str(ROOT / "src"), tmp],
                                      stdout=subprocess.PIPE, text=True)
            try:
                self.assertEqual(holder.stdout.readline().strip(), "held")
                with self.assertRaises(lock.LockTimeout):
                    with lock.data_lock(Path(tmp), timeout=0):
                        pass
            finally:
                holder.kill()
                holder.wait(timeout=30)
                holder.stdout.close()
            self.assertTrue((Path(tmp) / lock.LOCK_NAME).exists())
            with lock.data_lock(Path(tmp), timeout=0):
                pass

    def test_cli_refuses_a_locked_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, lock.data_lock(Path(tmp)), \
                mock.patch.object(data_cli, "Fetcher", side_effect=AssertionError) as fetcher:
            self.assertEqual(quiet("--data-dir", tmp, "--lock-timeout", "0", "update"), 1)
            fetcher.assert_not_called()
            entry = json.loads((Path(tmp) / "update_log.jsonl").read_text("utf-8"))
            self.assertIn("locked", entry["detail"])


class WindowsBranchTest(unittest.TestCase):
    def test_no_other_unix_only_import(self) -> None:
        pattern = re.compile(r"^\s*(import|from) (fcntl|pwd|grp|resource|termios)\b", re.MULTILINE)
        sources = [p for d in ("src", "scripts", "deploy") for p in (ROOT / d).rglob("*.py")]
        found = [p.name for p in sources if pattern.search(p.read_text("utf-8"))]
        self.assertEqual(found, ["lock.py"])


class EmptySnapshotTest(unittest.TestCase):
    """A table with its header and no row: the empty state, not a stand-in for data."""

    def test_snapshot_verify_restore_and_a_changed_byte(self) -> None:
        empty = (",".join(draws.CANONICAL) + "\n").encode()
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                              capture_output=True, text=True).stdout.strip()
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data"
            (data / "raw").mkdir(parents=True)
            (data / "raw" / f"{hashlib.sha256(empty).hexdigest()}.bin").write_bytes(empty)
            (data / "canonical").mkdir()
            (data / "canonical" / "draws_L.csv").write_bytes(empty)
            first = snapshot.create(data, head)
            release = Path(first["path"])
            self.assertEqual(snapshot.verify(release, first["sums_sha256"]), [])
            self.assertEqual(snapshot.create(data, head)["state"], "unchanged")
            target = Path(tmp) / "restored"
            self.assertEqual(snapshot.restore(release, target, first["sums_sha256"]), [])
            copy = target / "canonical" / "draws_L.csv"
            copy.chmod(0o644)
            copy.write_bytes(copy.read_bytes() + b"\n")  # the real copy, altered
            self.assertEqual(snapshot.verify(target), ["changed: canonical/draws_L.csv"])


class SnapshotStateTest(unittest.TestCase):
    """T-202: the files set by hand. An empty table recorded by save_raw, an empty stop as
    ``touch`` leaves it and exceptions without any date: no draw and no date is made up."""

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name) / "data"
        self.places = Path(temp.name)
        table = (",".join(draws.CANONICAL) + "\n").encode()
        store.save_raw(self.data, table, "local:empty-table", "empty-table:state")

    def create(self) -> dict[str, str]:
        return snapshot.create(self.data, "0" * 40)

    def restored(self, taken: dict[str, str]) -> Path:
        release = Path(taken["path"])
        self.assertEqual(snapshot.verify(release, taken["sums_sha256"]), [])
        target = self.places / f"restored-{release.name}"
        self.assertEqual(snapshot.restore(release, target, taken["sums_sha256"]), [])
        return target

    def test_the_names_are_those_of_their_writers(self) -> None:
        self.assertEqual(snapshot.STATE, (routine.EXCEPTIONS_FILE, daily.STOP_FILE))

    def test_kept_as_copies_and_each_change_is_new_content(self) -> None:
        old = self.create()  # as made before these files existed
        self.assertEqual(self.create()["state"], "unchanged")
        exceptions, stop = (self.data / name for name in snapshot.STATE)
        seen = [old]
        for change in (lambda: stop.touch(),
                       lambda: exceptions.write_bytes(b"{}\n"),
                       lambda: exceptions.write_bytes(b'{"L": {}, "P": {}}\n'),
                       lambda: stop.unlink()):  # as daily-resume does
            change()
            taken = self.create()
            self.assertEqual(taken["state"], "created")
            self.assertNotIn(taken["path"], [one["path"] for one in seen])
            self.assertEqual(self.create(), {**taken, "state": "unchanged"})
            target = self.restored(taken)
            for path in (exceptions, stop):
                copy, kept = target / path.name, Path(taken["path"]) / path.name
                self.assertEqual(copy.exists(), path.exists())
                if path.exists():
                    self.assertEqual(copy.read_bytes(), path.read_bytes())
                    self.assertFalse(kept.samefile(path))  # a copy, not a hard link
            seen.append(taken)
        self.restored(old)  # a snapshot without them still verifies and restores

    def test_a_stop_that_cannot_be_read_is_still_a_stop(self) -> None:
        """A refused read is put in by hand: root, who may run this, is never refused."""
        stop = self.data / daily.STOP_FILE
        stop.touch()
        copy = shutil.copyfile

        def refused(source: Path, target: Path) -> object:
            if Path(source) == stop:
                raise PermissionError(source)
            return copy(source, target)

        with mock.patch.object(shutil, "copyfile", refused), \
                self.assertLogs(snapshot.__name__, "WARNING"):
            taken = self.create()
        self.assertEqual((self.restored(taken) / daily.STOP_FILE).read_bytes(), b"")


def real_failure(data: str) -> None:
    """A real failed publish: no repository is set, so nothing leaves this machine."""
    with mock.patch.dict(os.environ, {"LOTTO_STUDIO_BUNDLE_REPO": ""}), \
            contextlib.redirect_stderr(io.StringIO()):
        assert data_cli.main(["--data-dir", data, "publish", "--github"]) == 1


class PublishStateTest(unittest.TestCase):
    """T-292: `status` on an empty directory; nothing shows a send unless the state says so."""

    def problems(self, data: str, repo: str) -> list[str]:
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"LOTTO_STUDIO_BUNDLE_REPO": repo}), \
                contextlib.redirect_stdout(out):
            data_cli.main(["--data-dir", data, "status"])
        found = json.loads(out.getvalue())["problems"]
        return [p for p in found if p.startswith("publish_")]

    def test_no_state_is_unknown_only_where_publishing_is_on(self) -> None:
        for repo in ("", "  ", githubstore.CODE_REPO):
            with self.subTest(repo=repo), tempfile.TemporaryDirectory() as tmp:
                wanted = ["publish_unknown"] if nas_run._publishes(
                    {"LOTTO_STUDIO_BUNDLE_REPO": repo}) else []
                self.assertEqual(self.problems(tmp, repo), wanted)

    def test_a_state_that_cannot_be_read_is_unknown_and_a_failure_stays_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / data_cli.PUBLISH_STATE
            state.touch()  # nothing to parse
            self.assertEqual(self.problems(tmp, githubstore.CODE_REPO), ["publish_unknown"])
            self.assertEqual(self.problems(tmp, ""), [])
            state.unlink()
            state.mkdir()  # cannot be read
            self.assertEqual(self.problems(tmp, githubstore.CODE_REPO), ["publish_unknown"])
            state.rmdir()
            real_failure(tmp)
            self.assertEqual(self.problems(tmp, githubstore.CODE_REPO), ["publish_failed"])

    def test_the_report_of_the_pc_can_name_it(self) -> None:
        self.assertIn("publish_unknown", owner_report.PROBLEMS)


def refuse_updates(data: Path, times: int) -> list[str]:
    """Real records: `update` started while the directory is locked, as often as asked. The
    log's lines; their times are the clock of this machine."""
    with lock.data_lock(data):
        for _ in range(times):
            quiet("--data-dir", str(data), "--lock-timeout", "0", "update")
    return (data / "update_log.jsonl").read_text("utf-8").splitlines()


def window(day: date) -> str:
    """A target of README's $days."""
    return f"{day}:{day + timedelta(days=1)}"


@unittest.skipUnless(os.name == "posix" and shutil.which("sh"), "needs a POSIX shell")
class EvidenceShellTest(unittest.TestCase):
    """T-292, T-31: the NAS part of README's evidence block, run by this machine's shell. `sudo`
    is a stand-in that only returns an exit code or runs a real command on real files; the
    log records are those of real refusals. No output of the NAS is made up. No real record
    with `for`, `stored` or an HTTP status exists here: those are not run. PowerShell and DSM
    are not run."""

    # what follows `sudo`, mostly `/usr/local/bin/docker exec <container>`
    STAND_IN = """grep() { if [ -n "$GREP" ]; then return "$GREP"; fi; command grep "$@"; }
    sudo() {
      if [ "$1" = true ]; then return "$SUDO"; fi
      if [ "$1" = /usr/syno/bin/synoschedtask ]; then return "$DSM"; fi
      shift 3
      case "$1" in
        true) return "$TRUE" ;;
        printenv) printenv "$2" ;;
        cat) if [ -n "$WARN" ]; then ls "$DATA/none" >&2; fi; cat "$DATA${2#/data}" ;;
        date) date -u -r "$DATA${4#/data}" ;;
        *) if [ -n "$STATUS" ]; then return "$STATUS"; fi
           "$PY" -I -B "$CLI" --data-dir "$EMPTY" status ;;
      esac
    }
    """
    FILES = ("update_log.jsonl", "daily_log.jsonl", "publish_state.json")
    LOGS = FILES[:2]

    @classmethod
    def setUpClass(cls) -> None:
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.lines = refuse_updates(Path(temp.name), 13)
        cls.real = Path(temp.name) / "update_log.jsonl"

    @staticmethod
    def program(days: str = "") -> str:
        """The text PowerShell would hand to ssh; ``days`` instead of README's targets."""
        readme = (ROOT / "deploy/nas/README.md").read_text("utf-8")
        block = re.search(r"### 一次收集定時執行的證據\n.*?```powershell\n(.*?)```", readme, re.S)[1]
        values: dict[str, str] = {}

        def expand(text: str) -> str:
            return re.sub(r"`\$|\$(\w+)", lambda m: values[m[1]] if m[1] else "$", text)

        for name, text in re.findall(r"^ +\$(exec|cli|days|dsm) = [\"'](.*)[\"']$", block, re.M):
            values[name] = expand(text)
        if days:
            values["days"] = days
        nas = re.search(r"^ +\$nas = (.*?)\n +try \{", block, re.M | re.S)[1]
        return " ".join(expand(part) for part in re.findall(r'"([^"]*)"', nas))

    def run_it(self, shell: str, present: tuple[str, ...] = FILES, empty: str = "",
               logs: Path | None = None, days: str = "", state: Path = ROOT / "README.md",
               **codes: str) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as tmp:
            data, bare = Path(tmp) / "data", Path(tmp) / "bare"
            data.mkdir()
            bare.mkdir()
            for name in present:  # publish_state: only whether it can be read matters here
                (data / name).symlink_to(
                    (logs or self.real) if name in self.LOGS else state)
            if empty:
                (data / empty).unlink()
                (data / empty).touch()
            env = os.environ | {
                "DATA": str(data), "EMPTY": str(bare), "PY": sys.executable, "LC_ALL": "C",
                "CLI": str(ROOT / "scripts/data_cli.py"), "SUDO": "0", "TRUE": "0", "DSM": "0",
                "WARN": "",
                "STATUS": "", "GREP": "", "LOTTO_STUDIO_BUNDLE_REPO": githubstore.CODE_REPO} | codes
            return subprocess.run([shell, "-c", self.STAND_IN + self.program(days)], env=env,
                                  capture_output=True, text=True, timeout=300)

    @staticmethod
    def section(done: subprocess.CompletedProcess, name: str) -> list[str]:
        return done.stdout.split(f"== {name}\n")[1].split("\n== ")[0].splitlines()

    def recorded(self) -> tuple[date, list[str]]:
        """The event day whose window (from 16:00 UTC) holds the real records, and what
        may be printed of them."""
        times = [json.loads(line)["at"] for line in self.lines]
        day = (datetime.strptime(times[0], "%Y-%m-%dT%H:%M:%SZ") - timedelta(hours=16)).date()
        return day, [f"{at} failed" for at in times]

    def test_complete_only_when_every_required_section_was_read(self) -> None:
        shells = [s for s in ("sh", "bash") if shutil.which(s)]
        for shell in shells:
            with self.subTest(shell=shell, case="all read, status warns"):
                done = self.run_it(shell)  # the real status of an empty directory exits 1
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertIn("exit=1", done.stdout)
                self.assertNotIn("INCOMPLETE", done.stdout)
            for case, arguments, told in (
                    ("status refused", {"STATUS": "2"}, "status exit=2"),
                    ("status printed nothing", {"STATUS": "1"}, "status exit=1"),
                    ("no update log", {"present": self.FILES[1:]}, "update_log exit=1 NV=error"),
                    ("empty update log", {"empty": "update_log.jsonl"},
                     "update_log exit=0 NV=empty"),
                    ("no daily log", {"present": self.FILES[::2]}, "daily_log exit=1 NV=error"),
                    ("no record in the file", {"logs": ROOT / "README.md"},
                     "update_log exit=0 NV=unreadable"),
                    ("not a file", {"logs": ROOT}, "update_log exit=1 NV=error"),
                    ("the selection fails", {"GREP": "2"}, "update_log target=2026-12-29 NV=error"),
                    ("no publish state", {"present": self.FILES[:2]}, "publish_state exit=1")):
                with self.subTest(shell=shell, case=case):
                    done = self.run_it(shell, **arguments)
                    self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
                    self.assertIn(f"INCOMPLETE {told}\n", done.stdout)
                    if "GREP" in arguments:  # a failed selection is not "no event"
                        self.assertNotRegex(done.stdout, r"target=\S+ none")
                    self.assertIn("== end", done.stdout)  # the other sections still ran
            for case, codes, told in (
                    ("sudo refused", {"SUDO": "1"}, "INCOMPLETE sudo NV=denied\n"),
                    ("container refused", {"TRUE": "1"}, "INCOMPLETE container NV=error\n")):
                with self.subTest(shell=shell, case=case):
                    done = self.run_it(shell, **codes)
                    self.assertEqual((done.returncode, done.stdout), (3, told))

    def test_the_target_days_by_the_time_of_the_event_and_only_the_listed_fields(self) -> None:
        """A day with records, one the log has passed without any, one it has not reached.
        The printed section is compared whole: nothing of `detail` is in it."""
        day, rows = self.recorded()
        before, after = day - timedelta(days=2), day + timedelta(days=2)
        done = self.run_it("sh", days=f"{window(before)} {window(day)} {window(after)}")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        newest = rows[-1].split()[0]
        for name in ("update_log", "daily_log"):  # the same real records stand for both
            with self.subTest(name=name):
                self.assertEqual(self.section(done, name), [
                    f"newest={newest}", f"target={before} none", f"target={day}",
                    *rows[:12], "truncated", f"target={after} NV=stale"])
        self.assertNotIn("holder", done.stdout)

    def test_the_part_to_send_back_holds_only_what_is_listed(self) -> None:
        """What the Owner pastes: the real status of an empty directory, in short. Compared
        whole, so nothing else of it (detail, hashes, paths) can be in there."""
        day, rows = self.recorded()
        for shell in (s for s in ("sh", "bash") if shutil.which(s)):
            with self.subTest(shell=shell), tempfile.TemporaryDirectory() as tmp:
                real_failure(tmp)
                state = Path(tmp) / data_cli.PUBLISH_STATE
                done = self.run_it(shell, days=window(day), state=state)
                sent = datetime.fromtimestamp(int(state.stat().st_mtime), timezone.utc)
                status = json.loads(self.section(done, "status")[0])

                def told(values: list[str]) -> str:
                    return f"[{', '.join(values)}]"

                games = [f"{game} " + " ".join(
                    f"{key}={told(status['games'][game][key])}"
                    for key in ("checked", "overdue", "awaiting_yearly")) for game in "LP"]
                self.assertEqual(self.section(done, "share"), [
                    f"status exit=1 problems={told(status['problems'])}", *games,
                    f"publish=false at={sent:%a %b %e %H:%M:%S UTC %Y}"])
                shared = done.stdout.split("== share\n")[1]
                self.assertEqual(re.findall("^== (.*)$", shared, re.M),
                                 ["update_log", "daily_log", "end exit=0"])
                self.assertIn(rows[0], shared)

    def test_the_part_to_send_back_says_what_is_missing(self) -> None:
        done = self.run_it("sh", present=self.FILES[1:], STATUS="2")
        self.assertEqual(self.section(done, "share")[:3], ["status exit=2 NV", "L NV", "P NV"])
        self.assertIn("publish=NV\n", done.stdout)  # a file without the field
        self.assertTrue(done.stdout.endswith(
            "== end exit=4 INCOMPLETE: status exit=2; update_log exit=1 NV=error;\n"), done.stdout)

    def test_what_a_good_read_says_on_the_side_is_no_row(self) -> None:
        """PR 430 audit, P3: a real complaint of `ls`, while the log itself is read."""
        day, rows = self.recorded()
        done = self.run_it("sh", days=window(day), WARN="1")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNotIn("unreadable_rows", done.stdout)
        self.assertIn(rows[0], self.section(done, "update_log"))

    def test_a_cut_line_is_counted(self) -> None:
        """A real log with its last write cut off."""
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "update_log.jsonl"
            log.write_bytes(self.real.read_bytes()[:-10].split(b"\n", 11)[-1])  # the last two
            day, rows = self.recorded()
            before = day - timedelta(days=2)
            done = self.run_it("sh", logs=log, days=f"{window(day)} {window(before)}")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.section(done, "update_log"), [
            f"newest={rows[-2].split()[0]}", "unreadable_rows=1", f"target={day}", rows[-2],
            # no row to be read for it is not "no event" while one could not be read
            f"target={before} NV=unreadable"])

    @unittest.skipUnless(os.path.exists("/proc/sys/vm/drop_caches"), "needs Linux")
    def test_a_log_that_may_not_be_read_is_denied(self) -> None:
        """A write-only file of the kernel: nobody may read it, root included."""
        done = self.run_it("sh", logs=Path("/proc/sys/vm/drop_caches"))
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        for name in ("update_log", "daily_log"):
            self.assertIn(f"INCOMPLETE {name} exit=1 NV=denied\n", done.stdout)

    def test_publishing_off_and_the_optional_section(self) -> None:
        done = self.run_it("sh", present=self.FILES[:2], LOTTO_STUDIO_BUNDLE_REPO="")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("publishing=off", done.stdout)
        self.assertIn("dsm=NV none", done.stdout)
        done = self.run_it("sh", DSM="1")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("dsm=NV error exit=1", done.stdout)
        self.assertNotIn("dsm=NV none", done.stdout)

    def test_windows_never_says_ok_with_a_section_missing(self) -> None:
        """Static: PowerShell is not run here, so the order of the lines is what is held."""
        readme = (ROOT / "deploy/nas/README.md").read_text("utf-8")
        ok = readme.index('"COLLECT-OK ')
        for guard in ('$miss += $f; "INCOMPLETE $f"', 'if ($LASTEXITCODE) { $miss += ',
                      'if ($miss) { throw '):
            with self.subTest(guard=guard):
                self.assertIn(guard, readme[:ok])

    def test_a_second_password_prompt_names_no_account(self) -> None:
        """Static: sudo may ask again inside the part to send back (PR 436 audit)."""
        program = self.program()
        self.assertLess(program.index("export SUDO_PROMPT=sudo:;"), program.index("sudo true"))

    def test_windows_powershell_can_pass_it_on(self) -> None:
        self.assertNotIn('"', self.program())  # 5.1 drops them from a native argument


class OwnerRunTest(unittest.TestCase):
    def test_the_desktop_step_names_only_what_the_app_shows(self) -> None:
        """T-35. Static: every quoted label of step B2 is in the UI sources."""
        text = (ROOT / "deploy/owner_run.md").read_text("utf-8")
        step = text.split("## B2. ")[1].split("\n## ")[0]
        ui = "".join(p.read_text("utf-8") for p in (ROOT / "src/lotto_studio/ui").glob("*.py"))
        labels = set(re.findall("「([^」]+)」", step)) - {"相符／正常／描述"}
        self.assertGreater(len(labels), 15)
        for label in sorted(labels):
            with self.subTest(label=label):
                self.assertIn(label, ui)

    def test_what_the_owner_has_open_is_guarded_before_anything_is_pressed(self) -> None:
        """T-35 (L-A00 8295388183). Static: the order of the words is what is held."""
        text = (ROOT / "deploy/owner_run.md").read_text("utf-8")
        self.assertEqual(re.findall(".{0,6}(?<!不要)重新整理", text), [])
        self.assertNotIn("確定捨棄", text)  # the test run goes with its window, by no button
        self.assertNotIn("捨棄進度並解除鎖定", text)
        step = text.split("## B2. ")[1].split("\n## ")[0]
        for first, then in (
                ("**新視窗**", "按一次「產生號碼」"),
                ("「在這台裝置記住設定與紀錄」是關的", "「介面模式」選「進階」"),
                ("「策略預設」是「原始預設」", "「介面模式」選「進階」"),
                ("**本步整步跳過，記 NV**", "按一次「執行一批」"),
                ("什麼都不按，記 NV", "按一次「執行一批」"),
                ("按一次「執行一批」", "**只關掉這個新視窗**")):
            with self.subTest(first=first, then=then):
                self.assertLess(step.index(first), step.index(then))
        phone = text.split("\n## C. ")[1].split("\n## ")[0]
        ui = "".join(p.read_text("utf-8") for p in (ROOT / "src/lotto_studio/ui").glob("*.py"))
        for label in ("產生號碼", "策略預設", "求解時間", "自動放寬", "放寬紀錄", "放寬前後對照"):
            with self.subTest(phone=label):
                self.assertIn(f"「{label}」", phone)
                self.assertIn(label, ui)

    def test_step_three_rests_on_the_original_preset(self) -> None:
        """T-35. The settings of steps B2-2 and B2-3 on the real page, without any draw."""
        import test_ui_app as page

        for game in ("L", "P"):
            with self.subTest(game=game):
                app = page.start(game)
                self.assertEqual(app.selectbox(key="w_preset").value, "default")  # a new session
                app.number_input(key="w_m").set_value(1).run()
                app.multiselect(key=f"w_{game}_tails").set_value([1, 3, 5, 7, 9]).run()
                app.multiselect(key=f"w_{game}_include").set_value([2]).run()
                if game == "P":
                    app.multiselect(key="w_P_exclude2").set_value([1]).run()
                app.radio(key="w_mode").set_value("strict").run()
                response = page.generate(app).session_state["last_result"][1]
                self.assertEqual((response.status.value, response.relaxation_log),
                                 ("INFEASIBLE", []))
                app.radio(key="w_mode").set_value("auto_relax").run()
                response = page.generate(app).session_state["last_result"][1]
                self.assertEqual(response.status.value, "FEASIBLE")
                self.assertIn("S02", {e.condition for e in response.relaxation_log})
                ticket, = response.tickets
                self.assertTrue(all(x % 2 == 0 for x in ticket.main) and 2 in ticket.main)
                self.assertNotEqual(ticket.second, 1)
                shown = [m.value for m in app.markdown]
                self.assertIn("**放寬前後對照**", shown)
                self.assertTrue(any("放寬紀錄" in w.value for w in app.warning))

                app.checkbox(key=f"w_{game}_S02_locked").set_value(True).run()
                self.assertEqual(app.selectbox(key="w_preset").value, "custom")
                response = page.generate(app).session_state["last_result"][1]
                self.assertEqual((response.status.value, response.tickets), ("INFEASIBLE", []))
                app.selectbox(key="w_preset").set_value("random").run()
                self.assertFalse(app.session_state[f"w_{game}_S02_enabled"])
                app.radio(key="w_mode").set_value("strict").run()
                response = page.generate(app).session_state["last_result"][1]
                self.assertEqual(response.status.value, "FEASIBLE")

    def test_only_with_saving_off_is_a_changed_setting_kept_out_of_the_browser(self) -> None:
        """T-35. Static: the browser's answer is not substituted (PR 408 L-A07 P2). Why B2
        step 2 asks for the switch to be off, and never to switch it off."""
        source = (ROOT / "src/lotto_studio/ui/device_store.py").read_text("utf-8")
        for needed in ('elif state.get(_ON) and (text := _text()) is not None:\n'
                       '        data = {"op": "write", "value": text}',
                       'data = {"op": "clear" if state.get(_FORGET) else "idle"}',
                       "state[_FORGET], state[_LOADED] = True, True"):
            with self.subTest(needed=needed):
                self.assertIn(needed, source)

    def test_the_protecting_sentences_are_all_there(self) -> None:
        """T-35. Static (PR 408 L-A07 P3): none of these may be edited away unseen."""
        text = (ROOT / "deploy/owner_run.md").read_text("utf-8")
        top = text.split("\n## ")[0]
        b2 = text.split("## B2. ")[1].split("\n## ")[0]
        phone = text.split("## C. ")[1].split("\n## ")[0]
        for part, said in ((top, "**不要重新整理、不要關閉、不要在上面按任何按鈕**"),
                           (b2, "開著時，下面只在目前的彩種按一次、**不切換彩種**"),
                           (b2, "**也不要去關它，關掉就把保存的那一份刪了**"),
                           (b2, "頁面底部摘要沒有「必選」「排除」"),
                           (b2, "依程式推得（您這台畫面未驗）"), (b2, "只回是或否"),
                           (phone, "電腦的結果不代替手機")):
            with self.subTest(said=said):
                self.assertIn(said, part)
        self.assertLess(b2.index("在這台裝置記住設定與紀錄"), b2.index("按一次「產生號碼」"))
        # L-A00 8297755336: the phone warning comes before the step that opens the APP
        self.assertLess(phone.index("本節整節改天做，不要開新分頁"), phone.index("登入私人 APP"))
        self.assertIn("**先看 C 開頭那一段**", top)

    def test_long_run_progress_is_held_by_one_session_only(self) -> None:
        """T-35. Static: a run needs draws. B2 step 5 and the guard on open tabs rest on it."""
        from lotto_studio.ui import backtest_view

        text = (ROOT / "deploy/owner_run.md").read_text("utf-8")
        ui = ROOT / "src/lotto_studio/ui"
        view = (ui / "backtest_view.py").read_text("utf-8")
        self.assertIn("st.session_state.setdefault(LONG_RUNS, {})", view)
        for stored in ("device_store.py", "url_settings.py"):  # what outlives a session
            self.assertNotIn("backtest", (ui / stored).read_text("utf-8"))
        for said in ("只存在本次工作階段", "重新整理"):
            self.assertIn(said, backtest_view.LONG_NOTE)
        limit = backtest_view.PERIOD_LIMITS["engine"][0]
        self.assertGreater(backtest_view.LONG_PRESET, limit)  # one batch leaves it unfinished
        self.assertIn(f"一批最多 {limit} 期，超過 {backtest_view.TIME_BUDGET_S} 秒即停", text)

    def test_the_hash_comparison_names_what_both_sides_print(self) -> None:
        """T-35 (L-A00 8282715678). Static: PowerShell is not run here."""
        text = (ROOT / "deploy/owner_run.md").read_text("utf-8")
        health = (ROOT / "src/lotto_studio/ui/health_view.py").read_text("utf-8")
        self.assertIn('_whole("資料檔 SHA-256', health)
        self.assertIn('"observations_sha256": files', (ROOT / "scripts/data_cli.py").read_text("utf-8"))
        for needed in ("「資料檔 SHA-256」", "`observations_sha256`", "'^[0-9a-fA-F]{64}$'",
                       "{ 'NV' }", "elseif ($app -eq $nas) { '相符' } else { '不符' }",
                       "不證明每日暫存相同或發布是最新"):
            with self.subTest(needed=needed):
                self.assertIn(needed, text)

    def test_only_a_summary_is_asked_and_absence_proves_nothing(self) -> None:
        """T-292. Static: the owner's one entry, and its step for the NAS records."""
        text = (ROOT / "deploy/owner_run.md").read_text("utf-8")
        step = text.split("\n## B. ")[1].split("\n## C. ")[0]
        for gone in ("全部輸出", "輸出全文", "沒有＝NAS 沒取到"):
            self.assertNotIn(gone, text)
        for kept in ("去識別彙總", "不貼原始輸出", "不能**判「NAS 沒取到」",
                     "沒有 `publish_failed` 不代表已發布"):
            self.assertIn(kept, step)


class ComposeTest(unittest.TestCase):
    def test_isolation_and_pins(self) -> None:
        text = (ROOT / "deploy" / "nas" / "compose.yml").read_text("utf-8")
        for forbidden in ("ports:", "expose:", "network_mode", "privileged", "docker.sock",
                          "STOCK", "cpus", "\nname:"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, text)
        mounts = [line.strip()[2:].strip('"') for line in text.splitlines()
                  if line.strip().startswith('- "')]
        self.assertTrue(mounts)
        self.assertTrue(all(m.startswith("${LOTTO_ROOT:?}/") for m in mounts), mounts)
        # Dependencies come from requirements.txt, hash-checked; no second pin list here.
        self.assertIn("--require-hashes -r /tmp/req.txt", text)
        self.assertNotIn("==", text)
        self.assertRegex(text, r"image: python:3\.12-alpine@sha256:[0-9a-f]{64}\n")

    def test_data_packages_are_closed_under_dependencies(self) -> None:
        for name in nas_run.DATA_PACKAGES:
            for raw in metadata.requires(name) or []:
                needed = Requirement(raw)
                if needed.marker is None or needed.marker.evaluate({"extra": ""}):
                    with self.subTest(package=name, needs=needed.name):
                        self.assertIn(needed.name.lower(), nas_run.DATA_PACKAGES)

    def test_data_requirements_keep_their_hashes(self) -> None:
        source = (ROOT / "requirements.txt").read_text("utf-8")
        chosen = nas_run.data_requirements(source)
        names = [line.split("==")[0] for line in chosen.splitlines() if not line.startswith(" ")]
        self.assertEqual(names, list(nas_run.DATA_PACKAGES))
        for line in chosen.splitlines():
            self.assertIn(line, source.splitlines())
        self.assertNotIn("streamlit", chosen)
        with self.assertRaises(ValueError):
            nas_run.data_requirements("")


if __name__ == "__main__":
    unittest.main()

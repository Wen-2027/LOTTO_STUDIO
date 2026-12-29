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
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from importlib import metadata
from pathlib import Path
from unittest import mock

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts", "deploy/nas"):
    sys.path.insert(0, str(ROOT / extra))

import data_cli  # noqa: E402
import nas_run  # noqa: E402

from lotto_studio.data import daily, draws, lock, routine, snapshot, store  # noqa: E402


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

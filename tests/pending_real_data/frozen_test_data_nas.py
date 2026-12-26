"""Lock, snapshot, restore and NAS package tests. All inputs are abstract values."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from importlib import metadata
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts", "deploy/nas"):
    sys.path.insert(0, str(ROOT / extra))

import data_cli  # noqa: E402
import nas_run  # noqa: E402

from lotto_studio.data import draws, lock, snapshot, store, update  # noqa: E402

MAPPING = {c: c for c in ("period", "draw_date", *draws.MAIN, "extra")}


def add_abstract(data: Path, period: str = "999000001", day: str = "2000-01-03") -> None:
    csv = ",".join(MAPPING) + f"\n{period},{day},1,2,3,4,5,6,7\n"
    update.import_csv(data, "L", csv.encode(), "abstract-test", f"memory:{period}",
                      MAPPING, "%Y-%m-%d", None)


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
                mock.patch.object(data_cli, "Fetcher") as fetcher:
            self.assertEqual(quiet("--data-dir", tmp, "--lock-timeout", "0", "update"), 1)
            fetcher.assert_not_called()
            entry = json.loads((Path(tmp) / "update_log.jsonl").read_text("utf-8"))
            self.assertIn("locked", entry["detail"])


class FakeMsvcrt:
    """The two calls lock.py makes on Windows, with exclusive-lock behaviour."""

    LK_NBLCK, LK_UNLCK = 2, 0

    def __init__(self) -> None:
        self.held: dict[int, int] = {}
        self.calls: list[int] = []

    def locking(self, fd: int, mode: int, nbytes: int) -> None:
        # Far offset, so the holder information at offset 0 stays readable.
        assert (os.lseek(fd, 0, os.SEEK_CUR), nbytes) == (1 << 30, 1)
        key = os.fstat(fd).st_ino
        self.calls.append(mode)
        if mode == self.LK_UNLCK:
            assert self.held.pop(key) == fd
        elif self.held.setdefault(key, fd) != fd:
            raise OSError(13, "Permission denied")


def windows_lock(fake: FakeMsvcrt):
    """lock.py as Windows would import it; any use of fcntl raises ImportError."""
    spec = importlib.util.spec_from_file_location(
        "lotto_studio.data.lock_nt_under_test", ROOT / "src" / "lotto_studio" / "data" / "lock.py")
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {"msvcrt": fake, "fcntl": None}), \
            mock.patch.object(os, "name", "nt"):
        spec.loader.exec_module(module)
    return module


class WindowsBranchTest(unittest.TestCase):
    def test_lock_excludes_times_out_and_releases(self) -> None:
        fake = FakeMsvcrt()
        module = windows_lock(fake)
        with tempfile.TemporaryDirectory() as tmp:
            with module.data_lock(Path(tmp)):
                with self.assertRaisesRegex(module.LockTimeout, "pid"):
                    with module.data_lock(Path(tmp), timeout=0):
                        pass
            with self.assertRaises(KeyError), module.data_lock(Path(tmp), timeout=0):
                raise KeyError("abstract")
            self.assertEqual(fake.held, {})

    def test_write_command_runs_without_fcntl(self) -> None:
        fake = FakeMsvcrt()
        module = windows_lock(fake)
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(sys.modules, {"lotto_studio.data.lock": module, "fcntl": None}):
            csv, mapping = Path(tmp) / "a.csv", Path(tmp) / "m.json"
            csv.write_text(",".join(MAPPING) + "\n999000001,2000-01-03,1,2,3,4,5,6,7\n", "utf-8")
            mapping.write_text(json.dumps(MAPPING), "utf-8")
            code = quiet("--data-dir", str(Path(tmp) / "d"), "import", "--game", "L",
                         "--file", str(csv), "--mapping", str(mapping),
                         "--date-format", "%Y-%m-%d", "--source-id", "abstract-test")
            self.assertEqual(code, 0)
        self.assertEqual(fake.calls, [fake.LK_NBLCK, fake.LK_UNLCK])

    def test_snapshot_leaves_files_writable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            add_abstract(data)
            nt = SimpleNamespace(name="nt", link=os.link)
            with mock.patch.object(snapshot, "os", nt):
                release = Path(snapshot.create(data, "abstract")["path"])
            for path in [*release.rglob("*"), *(data / "canonical").iterdir()]:
                if path.is_file():
                    self.assertTrue(path.stat().st_mode & 0o200, path)

    def test_no_other_unix_only_import(self) -> None:
        pattern = re.compile(r"^\s*(import|from) (fcntl|pwd|grp|resource|termios)\b", re.MULTILINE)
        sources = [p for d in ("src", "scripts", "deploy") for p in (ROOT / d).rglob("*.py")]
        found = [p.name for p in sources if pattern.search(p.read_text("utf-8"))]
        self.assertEqual(found, ["lock.py"])


class SnapshotTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        add_abstract(self.data)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def take(self) -> Path:
        return Path(snapshot.create(self.data, "abstract-ref")["path"])

    def test_create_verify_and_versioning(self) -> None:
        first = snapshot.create(self.data, "abstract-ref")
        self.assertEqual(snapshot.verify(Path(first["path"]), first["sums_sha256"]), [])
        known = next((self.data / "raw").iterdir()).read_bytes()
        store.save_raw(self.data, known, "abstract-test", "again")  # only the log grows
        self.assertEqual(snapshot.create(self.data, "x")["state"], "unchanged")
        add_abstract(self.data, "999000002", "2000-01-10")
        second = self.take()
        self.assertNotEqual(str(second), first["path"])
        # The older version still holds the older content.
        self.assertEqual(snapshot.verify(Path(first["path"]), first["sums_sha256"]), [])
        self.assertEqual(snapshot.verify(second), [])

    def test_damage_is_reported(self) -> None:
        release = self.take()
        sums = snapshot.sha256_file(release / snapshot.SUMS_NAME)
        csv = release / "canonical" / "draws_L.csv"
        csv.chmod(0o644)
        csv.write_text(csv.read_text("utf-8").replace(",7,", ",8,"), "utf-8")
        self.assertIn("changed: canonical/draws_L.csv", snapshot.verify(release))
        # Rewriting the list as well is caught by the row hash and the noted sum.
        listing = release / snapshot.SUMS_NAME
        old = snapshot.read_sums(listing)["canonical/draws_L.csv"]
        listing.chmod(0o644)
        listing.write_text(listing.read_text("utf-8").replace(old, snapshot.sha256_file(csv)),
                           "utf-8")
        errors = snapshot.verify(release, sums)
        self.assertTrue(any("row hash" in e for e in errors), errors)
        self.assertTrue(any("expected SHA-256" in e for e in errors), errors)
        (release / "extra.txt").write_text("x", "utf-8")
        next((release / "raw").iterdir()).unlink()
        errors = snapshot.verify(release)
        self.assertIn("not listed: extra.txt", errors)
        self.assertTrue(any(e.startswith("missing: raw/") for e in errors))
        self.assertTrue(snapshot.verify(self.data))  # no sum list

    def test_restore_and_drill(self) -> None:
        release, target = self.take(), Path(self.tmp.name) / "restored"
        self.assertEqual(snapshot.restore(release, target), [])
        self.assertEqual((target / "canonical" / "draws_L.csv").read_bytes(),
                         (release / "canonical" / "draws_L.csv").read_bytes())
        with self.assertRaises(ValueError):
            snapshot.restore(release, target)  # never overwrites
        args = ("--data-dir", str(self.data))
        self.assertEqual(quiet(*args, "restore", "--snapshot", str(release)), 0)
        self.assertEqual(list(self.data.glob(".drill-*")), [])
        self.assertEqual(quiet(*args, "verify", "--snapshot", str(release)), 0)
        self.assertEqual(quiet(*args, "verify", "--snapshot", str(self.data)), 1)
        self.assertEqual(quiet(*args, "restore", "--snapshot", str(release), "--to",
                               str(ROOT / "tests" / "refused")), 1)
        self.assertFalse((ROOT / "tests" / "refused").exists())

    def test_cli_snapshot_and_damaged_raw(self) -> None:
        self.assertEqual(quiet("--data-dir", str(self.data), "snapshot"), 0)
        raw = next((self.data / "raw").iterdir())
        raw.chmod(0o644)
        raw.write_bytes(b"abstract")
        add_abstract(self.data, "999000002", "2000-01-10")
        with self.assertRaisesRegex(ValueError, "raw files"):
            snapshot.create(self.data, "x")
        self.assertEqual(list((self.data / "releases").glob(".tmp-*")), [])
        with self.assertRaisesRegex(ValueError, "nothing"):
            snapshot.create(Path(self.tmp.name) / "empty", "x")


class NasRunTest(unittest.TestCase):
    ENV = {"LOTTO_CODE_SHA": "a" * 40, "LOTTO_DATA_DIR": "/abstract"}

    def test_next_run(self) -> None:
        now = datetime(2000, 1, 3, 12, 0, tzinfo=nas_run.TAIPEI)
        run = nas_run.next_run(now, "20:30", 4)
        self.assertEqual(run.isoformat(), "2000-01-04T00:30:00+08:00")
        early = datetime(2000, 1, 4, 0, 10, tzinfo=nas_run.TAIPEI)
        self.assertEqual(nas_run.next_run(early, "20:30", 4), run)
        self.assertEqual(nas_run.next_run(run, "20:30", 4).day, 5)
        for draw_time, delay in (("", 4), ("24:00", 4), ("8:30", 4), ("20:30", -1),
                                 ("20:30", float("nan"))):
            with self.subTest(draw_time=draw_time, delay=delay), self.assertRaises(ValueError):
                nas_run.next_run(now, draw_time, delay)

    def run_with(self, env: dict[str, str], codes: list[int]) -> tuple[int, list[list[str]]]:
        calls: list[list[str]] = []

        def fake(command: list[str], timeout: float) -> SimpleNamespace:
            calls.append(command)
            return SimpleNamespace(returncode=codes[len(calls) - 1])

        return nas_run.run_once(env, ROOT, fake), calls

    def test_snapshot_only_after_a_good_update(self) -> None:
        env = self.ENV | {"LOTTO_CODE_DIGEST": nas_run.code_digest(ROOT)}
        code, calls = self.run_with(env, [0, 0])
        self.assertEqual((code, [c[6] for c in calls]), (0, ["update", "snapshot"]))
        code, calls = self.run_with(env | {"LOTTO_IMPORT_PLAN": "/p.json"}, [2])
        self.assertEqual((code, len(calls), calls[0][-2:]), (2, 1, ["--import-plan", "/p.json"]))

    def test_unpinned_or_changed_code_is_refused(self) -> None:
        for env in (self.ENV, self.ENV | {"LOTTO_CODE_DIGEST": "0" * 64},
                    {"LOTTO_CODE_SHA": "main",
                     "LOTTO_CODE_DIGEST": nas_run.code_digest(ROOT)}):
            with self.subTest(env=env), self.assertRaises(ValueError):
                self.run_with(env, [0, 0])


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
        unhashed = "numpy==1 \\\n    --hash=sha256:a\npandas==1\npython-dateutil==1\n"
        for bad in ("", unhashed):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                nas_run.data_requirements(bad)


if __name__ == "__main__":
    unittest.main()

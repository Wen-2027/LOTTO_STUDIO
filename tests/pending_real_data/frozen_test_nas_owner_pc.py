"""The PC side of the NAS: hand-over and backup. All draws are abstract values."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy" / "nas"))

import nas_run  # noqa: E402
import owner_pc  # noqa: E402
from test_data_nas import add_abstract  # noqa: E402

from lotto_studio.data import snapshot  # noqa: E402

SHA = "a" * 40


class OwnerPcTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pc, self.nas = Path(temp.name) / "pc", Path(temp.name) / "nas"
        self.nas.mkdir()
        add_abstract(self.pc)
        self.digest = nas_run.code_digest(ROOT)

    def call(self, *argv: object) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return owner_pc.main([str(a) for a in argv]), out.getvalue()

    def prepare(self, *extra: object, digest: str = "") -> tuple[int, str]:
        return self.call("prepare", "--nas", self.nas, "--sha", SHA, "--digest",
                         digest or self.digest, *extra)

    def test_hand_over(self) -> None:
        before = {p: p.read_bytes() for p in self.pc.rglob("*") if p.is_file()}
        stale = self.nas / "incoming" / "code" / "src" / "old.py"
        stale.parent.mkdir(parents=True)
        stale.write_text("", "utf-8")
        code, text = self.prepare("--data", self.pc)
        self.assertEqual(code, 0, text)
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
        for extra, digest in (((), "0" * 64), (("--data", self.nas), "")):
            code, _ = self.prepare(*extra, digest=digest)
            self.assertEqual(code, 1)
            self.assertFalse((self.nas / "incoming" / "handover.json").exists())

    def test_needs_no_installed_packages(self) -> None:
        """The PC's plain Python runs it: pandas and the like must not be imported."""
        code = ("import sys;sys.path.insert(0,sys.argv[1]);import owner_pc;"
                "sys.exit(any(m in sys.modules for m in ('pandas','numpy')))")
        done = subprocess.run([sys.executable, "-c", code, str(ROOT / "deploy" / "nas")])
        self.assertEqual(done.returncode, 0)


# Plays ssh and the NAS: runs the remote command, or the forced one of a listed key.
FAKE_SSH = """#!{python} -I
import os, subprocess, sys
root, argv = {root!r}, sys.argv[1:]
remote, keys = argv[-1], os.path.join(root, "home", ".ssh", "authorized_keys")
with open(os.path.join(root, "calls"), "a") as log:
    log.write(" ".join(argv[:-1]) + chr(10))
if "-i" in argv:
    public = open(argv[argv.index("-i") + 1] + ".pub").read().strip()
    lines = open(keys).read().splitlines() if os.path.exists(keys) else []
    mine = [line for line in lines if line.endswith(public)]
    if not mine or os.path.exists(os.path.join(root, "no-keys")):
        sys.exit(255)
    if mine[0].startswith('restrict,command="'):
        remote = mine[0].split('"')[1]
remote = remote.replace("/volume1/LOTTO_STUDIO", os.path.join(root, "nas"))
done = subprocess.run(["sh", "-c", remote], stdout=subprocess.PIPE,
                      env=dict(os.environ, HOME=os.path.join(root, "home")))
if os.path.exists(os.path.join(root, "failing")):
    done.returncode = 1
cut = os.path.join(root, "cut")
out = done.stdout[:int(open(cut).read())] if os.path.exists(cut) else done.stdout
sys.stdout.buffer.write(out)
sys.exit(done.returncode)
"""


@unittest.skipIf(os.name == "nt", "the stand-in for ssh is a script")
class BackupTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data, self.to = self.root / "nas" / "data", self.root / "backup"
        add_abstract(self.data)
        self.taken = snapshot.create(self.data, "abstract")
        self.name = Path(self.taken["path"]).name
        (Path(self.taken["path"]) / "@eaDir").mkdir()  # added by DSM later
        (Path(self.taken["path"]) / "@eaDir" / "x").write_text("x", "utf-8")
        (self.data / "releases" / ".tmp-abc").mkdir()  # a snapshot being made
        (self.root / "home").mkdir()
        programs = self.root / "bin"
        programs.mkdir()
        (programs / "ssh").write_text(FAKE_SSH.format(python=sys.executable, root=str(self.root)),
                                      "utf-8")
        (programs / "ssh-keygen").write_text(
            '#!/bin/sh\nfor f; do :; done\necho private > "$f"\necho "ssh-ed25519 AAAA x" > "$f.pub"\n',
            "utf-8")
        for program in programs.iterdir():
            program.chmod(0o755)
        patch = mock.patch.dict(os.environ, PATH=f"{programs}{os.pathsep}{os.environ['PATH']}")
        patch.start()
        self.addCleanup(patch.stop)

    def call(self, command: str, *argv: object, to: bool = True) -> tuple[int, str]:
        out = io.StringIO()
        extra = ["--to", self.to] if to else []
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = owner_pc.main([str(a) for a in (command, "--ssh", "me@nas", *argv, *extra)])
        return code, out.getvalue()

    def names(self) -> set[str]:
        return {p.name for p in self.to.iterdir()}

    def log(self) -> list[bool]:
        lines = (self.to / "backup_log.jsonl").read_text("utf-8").splitlines()
        return [json.loads(line)["ok"] for line in lines]

    def test_complete_and_repeatable(self) -> None:
        for _ in range(2):
            code, text = self.call("backup")
            self.assertEqual(code, 0, text)
            self.assertEqual(self.names(), {self.name, "backup_log.jsonl"})
        self.assertEqual(snapshot.verify(self.to / self.name, self.taken["sums_sha256"]), [])
        add_abstract(self.data, "999000002", "2000-01-06")
        newer = Path(snapshot.create(self.data, "abstract")["path"]).name
        self.assertEqual(self.call("backup")[0], 0)
        self.assertEqual(self.names(), {self.name, newer, "backup_log.jsonl"})  # older one stays

    def test_a_failure_leaves_nothing_in_the_way(self) -> None:
        source = next((Path(self.taken["path"]) / "raw").iterdir())
        good = source.read_bytes()
        source.chmod(0o644)
        source.unlink()  # not through the hard link to the original
        source.write_bytes(b"damaged")
        self.assertEqual(self.call("backup")[0], 1)
        self.assertEqual(self.names(), {"backup_log.jsonl"})
        source.write_bytes(good)
        for size in (0, 700, 5000):  # connection lost
            (self.root / "cut").write_text(str(size), "utf-8")
            self.assertEqual(self.call("backup")[0], 1, size)
            self.assertEqual(self.names(), {"backup_log.jsonl"})
        (self.root / "cut").unlink()
        (self.root / "failing").touch()  # all of it arrived, yet ssh reports a failure
        self.assertEqual(self.call("backup")[0], 1)
        self.assertEqual(self.names(), {"backup_log.jsonl"})
        (self.root / "failing").unlink()
        self.assertEqual(self.call("backup")[0], 0)
        self.assertEqual(self.log(), [False] * 5 + [True])

    def test_a_kept_backup_is_never_lost(self) -> None:
        self.assertEqual(self.call("backup")[0], 0)
        kept = next((self.to / self.name / "raw").iterdir())
        kept.write_bytes(b"damaged later")
        (self.root / "cut").write_text("700", "utf-8")
        self.assertEqual(self.call("backup")[0], 1)
        self.assertEqual(kept.read_bytes(), b"damaged later")  # nothing better at hand yet
        (self.root / "cut").unlink()
        code, text = self.call("backup")
        self.assertEqual(code, 0, text)
        aside = [n for n in self.names() if n.startswith("damaged-")]
        self.assertEqual(len(aside), 1)
        self.assertEqual((self.to / aside[0] / self.name / "raw" / kept.name).read_bytes(),
                         b"damaged later")
        self.assertEqual(snapshot.verify(self.to / self.name, self.taken["sums_sha256"]), [])

    def test_a_backup_in_use_is_not_taken_for_damaged(self) -> None:
        self.assertEqual(self.call("backup")[0], 0)
        kept = self.to / self.name
        real, walk, busy = Path.open, os.walk, PermissionError("in use")

        def locked(path: Path, *args: object, **kwargs: object) -> object:
            if path == kept / "SHA256SUMS":
                raise busy
            return real(path, *args, **kwargs)

        def closed(top: object, *args: object, onerror: object = None, **kwargs: object) -> object:
            if Path(top) == kept and onerror:
                onerror(busy)
            return walk(top, *args, onerror=onerror, **kwargs)

        with mock.patch.object(Path, "open", locked):
            self.assertEqual(self.call("backup")[0], 1)
        with mock.patch.object(os, "walk", closed), mock.patch.object(
                owner_pc, "verify", lambda path: ["missing: raw/x"]):
            self.assertEqual(self.call("backup")[0], 1)
        with mock.patch.object(owner_pc, "verify", side_effect=[["busy once"], []]):
            self.assertEqual(self.call("backup")[0], 0)
        self.assertEqual(self.names(), {self.name, "backup_log.jsonl"})

    def test_other_content_under_the_same_name_does_not_replace_it(self) -> None:
        self.assertEqual(self.call("backup")[0], 0)
        release = Path(self.taken["path"])
        shutil.rmtree(release)
        add_abstract(self.data, "999000002", "2000-01-06")
        Path(snapshot.create(self.data, "abstract")["path"]).rename(release)
        self.assertEqual(self.call("backup")[0], 1)
        self.assertEqual(snapshot.verify(self.to / self.name, self.taken["sums_sha256"]), [])
        self.assertEqual(self.names(), {self.name, "backup_log.jsonl"})

    def test_key_can_only_send(self) -> None:
        listed = self.root / "home" / ".ssh" / "authorized_keys"
        listed.parent.mkdir()
        listed.write_text("ssh-rsa OTHER other", "utf-8")  # no line end
        key = self.root / "pc" / "key"
        for _ in range(2):
            code, text = self.call("backup-key", "--key", key, to=False)
            self.assertEqual(code, 0, text)
        lines = [line for line in listed.read_text("utf-8").splitlines() if line]
        self.assertEqual(len(lines), 2)  # once only, the other line whole
        self.assertEqual(lines[0], "ssh-rsa OTHER other")
        self.assertTrue(lines[1].startswith('restrict,command="cd /volume1/LOTTO_STUDIO/data/'))
        self.assertEqual(self.call("backup", "--key", key)[0], 0)
        last = (self.root / "calls").read_text("utf-8").splitlines()[-1]
        self.assertIn("BatchMode=yes", last)
        listed.write_text("ssh-ed25519 AAAA x\n", "utf-8")  # the same key without limits
        self.assertEqual(self.call("backup-key", "--key", key, to=False)[0], 1)

    def test_key_refused_by_the_nas(self) -> None:
        (self.root / "no-keys").touch()
        code, text = self.call("backup-key", "--key", self.root / "key", to=False)
        self.assertEqual(code, 1)
        self.assertIn("手動備份", text)
        ssh_folder = self.root / "home" / ".ssh"
        self.assertEqual(ssh_folder.stat().st_mode & 0o777, 0o700)  # for the account only
        self.assertEqual((ssh_folder / "authorized_keys").stat().st_mode & 0o777, 0o600)
        shutil.rmtree(self.root / "home")  # account without a home folder
        self.assertEqual(self.call("backup-key", "--key", self.root / "key", to=False)[0], 1)
        self.assertFalse((self.root / "home").exists())
        self.assertEqual(self.call("backup")[0], 0)  # by hand it still works

    def test_unsafe_arguments(self) -> None:
        for argv in (("--share", "/volume1/x; rm y"), ("--ssh", "-oProxyCommand=x@y")):
            self.assertEqual(self.call("backup", *argv)[0] if argv[0] == "--share" else
                             owner_pc.main(["backup", f"--ssh={argv[1]}", "--to", str(self.to)]), 1)
        self.assertFalse((self.root / "calls").exists())


if __name__ == "__main__":
    unittest.main()

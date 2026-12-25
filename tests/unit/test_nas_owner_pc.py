"""The PC side of the NAS: hand-over and backup. All draws are abstract values."""
from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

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
        self.assertEqual(self.call("backup", "--nas", self.nas / "no", "--to", self.pc)[0], 1)

    def test_backup_is_complete_repeatable_and_notices_damage(self) -> None:
        add_abstract(self.nas / "data")
        taken = snapshot.create(self.nas / "data", "abstract")
        (Path(taken["path"]) / "@eaDir").mkdir()  # added by DSM later
        (Path(taken["path"]) / "@eaDir" / "x").write_text("x", "utf-8")
        to = self.pc.parent / "backup"
        for _ in range(2):
            code, text = self.call("backup", "--nas", self.nas, "--to", to)
            self.assertEqual(code, 0, text)
        copy = to / Path(taken["path"]).name
        self.assertEqual(snapshot.verify(copy, taken["sums_sha256"]), [])
        self.assertEqual({p.name for p in to.iterdir()}, {copy.name, "backup_log.jsonl"})
        next((copy / "raw").iterdir()).write_bytes(b"damaged")
        self.assertEqual(self.call("backup", "--nas", self.nas, "--to", to)[0], 1)
        log = [json.loads(line) for line in
               (to / "backup_log.jsonl").read_text("utf-8").splitlines()]
        self.assertEqual([entry["errors"] > 0 for entry in log], [False, False, True])

    def test_needs_no_installed_packages(self) -> None:
        """The PC's plain Python runs it: pandas and the like must not be imported."""
        code = ("import sys;sys.path.insert(0,sys.argv[1]);import owner_pc;"
                "sys.exit(any(m in sys.modules for m in ('pandas','numpy')))")
        done = subprocess.run([sys.executable, "-c", code, str(ROOT / "deploy" / "nas")])
        self.assertEqual(done.returncode, 0)


if __name__ == "__main__":
    unittest.main()

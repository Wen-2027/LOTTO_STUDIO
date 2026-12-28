"""What --expect-digest of scripts/real_data_check.py covers (T-134), as its help says it.

Only copies of the real files of this repository, altered; no draw data and no run of a check.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy" / "nas"))

import nas_run  # noqa: E402

COVERED = ("src/lotto_studio/__init__.py", "scripts/real_data_check.py",
           "deploy/nas/nas_run.py", "requirements.txt", "deploy/nas/compose.yml")
NOT_COVERED = ("streamlit_app.py", "tools/check_repo.py", "tests/unit/test_status.py",
               "src/lotto_studio/ui/remote.js", "deploy/nas/README.md")


def python(*arguments: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-I", "-B", *map(str, arguments)],
                          capture_output=True, encoding="utf-8", timeout=120)


class ExpectDigestTest(unittest.TestCase):
    def test_covered_files_change_the_digest_and_the_others_do_not(self) -> None:
        digest = nas_run.code_digest(ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)
            for folder in ("src", "scripts", "deploy", "tools", "tests/unit"):
                shutil.copytree(ROOT / folder, copy / folder,
                                ignore=shutil.ignore_patterns("__pycache__"))
            for name in ("requirements.txt", "streamlit_app.py"):
                shutil.copyfile(ROOT / name, copy / name)
            self.assertEqual(nas_run.code_digest(copy), digest)
            # the command the help gives for recomputing it
            printed = python(copy / "deploy" / "nas" / "nas_run.py", "--print-digest")
            self.assertEqual(printed.stdout.strip(), digest, printed.stderr[-500:])
            for name, changes in (*((name, True) for name in COVERED),
                                  *((name, False) for name in NOT_COVERED)):
                with self.subTest(name=name):
                    path = copy / name
                    kept = path.read_bytes()
                    path.write_bytes(kept + b"\n")
                    self.assertEqual(nas_run.code_digest(copy) != digest, changes)
                    path.write_bytes(kept)
            path = copy / COVERED[1]
            path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))  # other line endings
            self.assertNotEqual(nas_run.code_digest(copy), digest)

    def test_the_digest_of_an_altered_copy_is_refused_before_anything_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            top = Path(tmp).resolve()
            for folder in ("src", "scripts", "deploy"):
                shutil.copytree(ROOT / folder, top / "other" / folder,
                                ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copyfile(ROOT / "requirements.txt", top / "other" / "requirements.txt")
            changed = top / "other" / COVERED[0]
            changed.write_bytes(changed.read_bytes() + b"\n")
            (top / "data" / "observations").mkdir(parents=True)  # no data: not one file
            done = python(ROOT / "scripts" / "real_data_check.py", "--data-dir", top / "data",
                          "--report", top / "report.json",
                          "--expect-digest", nas_run.code_digest(top / "other"))
            self.assertEqual(done.returncode, 2, done.stderr[-500:])
            self.assertIn("digest differs", done.stderr)
            self.assertFalse((top / "report.json").exists())


if __name__ == "__main__":
    unittest.main()

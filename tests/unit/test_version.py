"""T-238: which code is running.

The git records are this repository's own and those git itself writes into a clone of it in a
temporary directory; the source files are copies of the real ones.
"""
from __future__ import annotations

import py_compile
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio import version  # noqa: E402


def git(where: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True,
                          encoding="utf-8", timeout=120).stdout.strip()


class Temporary(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)


class CommitTest(Temporary):
    def clone(self) -> tuple[Path, str]:
        clone = self.dir / "clone"
        git(ROOT, "clone", "--quiet", "--no-checkout", str(ROOT), str(clone))
        sha = git(clone, "rev-parse", "HEAD")
        git(clone, "branch", "-f", "probe", sha)
        git(clone, "symbolic-ref", "HEAD", "refs/heads/probe")
        return clone, sha

    def test_this_checkout(self) -> None:
        self.assertEqual(version.commit(ROOT), git(ROOT, "rev-parse", "HEAD"))

    def test_loose_packed_and_detached(self) -> None:
        clone, sha = self.clone()
        loose = clone / ".git" / "refs" / "heads" / "probe"
        self.assertTrue(loose.is_file())
        self.assertEqual(version.commit(clone), sha)
        git(clone, "pack-refs", "--all")
        self.assertFalse(loose.exists())
        self.assertEqual(version.commit(clone), sha)
        git(clone, "update-ref", "--no-deref", "HEAD", sha)
        self.assertEqual(version.commit(clone), sha)

    def test_worktree_file(self) -> None:
        clone, sha = self.clone()
        for name, args in (("branch", ("-b", "probe2")), ("detached", ("--detach",))):
            with self.subTest(name):
                tree = self.dir / name
                git(clone, "worktree", "add", "--quiet", "--no-checkout", *args, str(tree))
                self.assertTrue((tree / ".git").is_file())
                self.assertEqual(version.commit(tree), sha)
        shutil.rmtree(clone / ".git" / "worktrees")  # the directory the file names is gone
        self.assertEqual(version.commit(self.dir / "branch"), "")

    def test_missing_and_damaged(self) -> None:
        clone, sha = self.clone()
        head = clone / ".git" / "HEAD"
        ref = clone / ".git" / "refs" / "heads" / "probe"
        ref.write_bytes(ref.read_bytes()[:10])  # cut off
        self.assertEqual(version.commit(clone), "")
        ref.unlink()  # neither loose nor packed
        self.assertEqual(version.commit(clone), "")
        for content in (head.read_bytes()[:7], b"", b"\xff\xfe"):
            head.write_bytes(content)
            self.assertEqual(version.commit(clone), "", content)
        head.unlink()
        self.assertEqual(version.commit(clone), "")
        head.mkdir()  # cannot be read as a file
        self.assertEqual(version.commit(clone), "")
        self.assertEqual(version.commit(self.dir / "absent"), "")
        self.assertEqual(version.commit(self.dir), "")


class FingerprintTest(Temporary):
    def copy(self) -> Path:
        tree = self.dir / "tree"
        for name, path in version.source_files(ROOT):
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, tree / name)
        return tree

    def test_the_files_are_those_git_keeps(self) -> None:
        kept = git(ROOT, "ls-files", "--cached", "--others", "--exclude-standard", "--",
                   *version.TOP_FILES, "src/lotto_studio/*.py", "src/lotto_studio/*.js")
        self.assertEqual([name for name, _ in version.source_files(ROOT)],
                         sorted(kept.splitlines()))

    def test_each_top_file_counts(self) -> None:
        tree, before = self.copy(), version.fingerprint(ROOT)
        for name in ("streamlit_app.py", "requirements.txt", ".streamlit/config.toml"):
            with self.subTest(name):
                path = tree / name
                original = path.read_bytes()
                path.write_bytes(original + b"\n")
                self.assertNotEqual(version.fingerprint(tree), before)
                path.write_bytes(original)
                self.assertEqual(version.fingerprint(tree), before)

    def test_same_files_give_the_same_value_without_git(self) -> None:
        tree, expected = self.copy(), version.fingerprint(ROOT)
        self.assertEqual(len(expected), 64)
        self.assertEqual(version.fingerprint(tree), expected)
        self.assertIn("commit 讀不到", version.line(tree))
        self.assertIn(expected[:version.SHOWN], version.line(tree))
        for _, path in version.source_files(tree):  # as a Windows checkout writes them
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.assertEqual(version.fingerprint(tree), expected)
        cache = tree / "src" / "lotto_studio" / "__pycache__" / "version.pyc"
        py_compile.compile(str(tree / "src" / "lotto_studio" / "version.py"), str(cache))
        self.assertEqual(version.fingerprint(tree), expected)

    def test_a_change_is_seen_at_once(self) -> None:
        tree = self.copy()
        before = version.fingerprint(tree)
        page = tree / "src" / "lotto_studio" / "ui" / "pages.py"
        page.write_bytes(page.read_bytes() + b"\n")  # one byte, while the module stays loaded
        changed = version.fingerprint(tree)
        self.assertNotEqual(changed, before)
        page.rename(page.with_name("pages2.py"))
        self.assertNotIn(version.fingerprint(tree), (before, changed))
        shutil.rmtree(tree / "src")
        self.assertEqual(version.fingerprint(tree), "")
        self.assertIn("程式指紋 算不出", version.line(tree))
        self.assertEqual(version.fingerprint(self.dir / "absent"), "")

    def test_the_command_prints_what_the_page_shows(self) -> None:
        tree = self.copy()
        done = subprocess.run(
            [sys.executable, "-X", "utf8", "-I", "-B",
             str(ROOT / "src" / "lotto_studio" / "version.py"), str(tree)],
            capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, version.line(tree)))


class PageTest(unittest.TestCase):
    def test_the_health_page_shows_it_without_data(self) -> None:
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()
        app.segmented_control(key="w_page").set_value("資料健康").run()
        self.assertEqual(len(app.exception), 0)
        self.assertIn(version.line(), [c.value for c in app.caption])


if __name__ == "__main__":
    unittest.main()

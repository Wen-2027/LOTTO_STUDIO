"""Store check on the Owner's PC without a pretended GitHub (D-089).

What runs: the real tool with an illegal repository name or with nothing typed, and its
request functions while no connection can be made (a proxy that is a closed port of this
machine). No repository answer, token or key is made up, so no verdict about a real
repository is verified here.
"""
from __future__ import annotations

import ast
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for extra in (ROOT / "src", ROOT / "deploy" / "nas"):
    sys.path.insert(0, str(extra))

import owner_pc  # noqa: E402

TREE = ast.parse((ROOT / "deploy" / "nas" / "owner_pc.py").read_text("utf-8"))


def function(name: str) -> ast.FunctionDef:
    return next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == name)


def unreachable() -> dict[str, str]:
    """A real proxy setting that leads nowhere: no request leaves this machine."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        proxy = f"http://127.0.0.1:{probe.getsockname()[1]}"
    return {"https_proxy": proxy, "HTTPS_PROXY": proxy, "no_proxy": "", "NO_PROXY": ""}


def check_store(repo: str, typed: str = "") -> subprocess.CompletedProcess:
    """A session of its own, so that getpass reads the given lines and no terminal."""
    return subprocess.run(
        [sys.executable, "-I", "-B", str(ROOT / "deploy" / "nas" / "owner_pc.py"),
         "check-store", "--repo", repo], input=typed, capture_output=True, encoding="utf-8",
        env={**os.environ, **unreachable(), "PYTHONIOENCODING": "utf-8"},
        start_new_session=True, timeout=60)


class CheckStoreTest(unittest.TestCase):
    def test_needs_no_installed_packages(self) -> None:
        text = (ROOT / "deploy" / "nas" / "owner_pc.py").read_text("utf-8")
        for name in ("cryptography", "pandas", "githubstore", "bundle import"):
            self.assertNotIn(f"import {name}", text)
            self.assertNotIn(f"from {name}", text)

    @unittest.skipIf(os.name == "nt", "getpass of Windows reads the console")
    def test_what_the_owner_types(self) -> None:
        """An illegal repository is refused before anything is asked; nothing typed, before
        anything is sent. Real tokens and keys of a wrong kind are not covered."""
        done = subprocess.run(
            [sys.executable, "-B", str(ROOT / "deploy" / "nas" / "owner_pc.py"), "check-store",
             "--repo", f"{owner_pc.CODE_REPO.split('/')[0]}/.."], stdin=subprocess.DEVNULL,
            capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            start_new_session=True, timeout=60)
        self.assertEqual(done.returncode, 1)
        self.assertIn("--repo 的格式", done.stderr)
        self.assertEqual(done.stdout, "")
        done = check_store(owner_pc.CODE_REPO, "\n\n\n")
        self.assertEqual(done.returncode, 1)
        self.assertIn("權杖格式不符", done.stderr)
        self.assertNotIn("項通過", done.stdout)

    def test_what_cannot_be_read_does_not_pass(self) -> None:
        """No answer at all (no token is sent): never a pass. Other statuses are not covered."""
        repo = owner_pc.CODE_REPO
        with mock.patch.dict(os.environ, unreachable()):
            self.assertEqual(owner_pc.github("", f"/repos/{repo}")[0], 0)
            self.assertIsNone(owner_pc.fetched("", f"/repos/{repo}"))
            self.assertIsNone(owner_pc.may_write("", repo))
            self.assertEqual(owner_pc.only_sees("", repo), owner_pc.LOOK)
            self.assertEqual(owner_pc.only_contents("", repo), owner_pc.LOOK)
            self.assertIn("讀不到", owner_pc.lifetime("", repo))
        self.assertEqual([owner_pc.verdict(good, known) for known in (True, False)
                          for good in (True, False)],
                         [owner_pc.PASS, owner_pc.FAIL, owner_pc.LOOK, owner_pc.LOOK])

    def test_fetching_the_bundle_with_the_read_token(self) -> None:
        """Without an answer nothing is written. Static: an existing file is never replaced."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, unreachable()):
            target = Path(tmp) / owner_pc.BUNDLE
            with self.assertRaisesRegex(owner_pc.Stop, "取回失敗"):
                owner_pc.take("", owner_pc.CODE_REPO, target)
            self.assertFalse(target.exists())
        self.assertIn("save.open('xb')", ast.unparse(function("take")))
        good = next(n for n in function("check_store").body if isinstance(n, ast.If)
                    and ast.unparse(n.test) == "good < len(results)")
        self.assertIsInstance(good.body[0], ast.Return)

    def test_all_good(self) -> None:
        """Static only: the one thing ever sent is a fixed text, and a token follows no
        redirection. No check is shown to pass."""
        sent = [ast.unparse(n) for n in ast.walk(TREE) if isinstance(n, ast.Call)
                and ast.unparse(n.func) == "github" and len(n.args) + sum(
                    k.arg == "body" for k in n.keywords) > 2]
        self.assertEqual(sent, ["github(token, f'/repos/{repo}/git/blobs', "
                                "{'content': 'permission test', 'encoding': 'utf-8'})"])
        request = ast.unparse(function("github"))
        self.assertIn("add_unredirected_header('Authorization'", request)
        self.assertIn("build_opener(NoRedirect)", request)
        self.assertEqual(ast.unparse(function("redirect_request").body[0]), "return None")
        self.assertTrue(owner_pc.GITHUB.startswith("https://"))


if __name__ == "__main__":
    unittest.main()

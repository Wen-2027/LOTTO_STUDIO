"""D-094: the private deployment is built from a bundle and read without any credential.

Draw data is never made up (D-089): the only bundle here has no draws at all
(scripts/empty_bundle.py, D-087) and its key comes from the real generator.
"""
from __future__ import annotations

import base64
import importlib.util
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.ui import deploy_data  # noqa: E402


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILD = load("cloud_build", ROOT / "deploy" / "cloud" / "build.py")
EMPTY = load("empty_bundle", ROOT / "scripts" / "empty_bundle.py")


class DeployDataTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)

    def test_the_public_repository_carries_no_deployment_data(self) -> None:
        self.assertFalse(deploy_data.configured())
        self.assertIn("private_data/", (ROOT / ".gitignore").read_text("utf-8").split())

    def test_a_file_that_is_not_a_signed_bundle_is_refused(self) -> None:
        shutil.copy(ROOT / "README.md", self.dir / deploy_data.BUNDLE)
        key = BUILD.bundle.verify_key(os.urandom(32))
        (self.dir / deploy_data.VERIFY_KEY).write_text(key, "ascii")
        with mock.patch.object(deploy_data, "DIR", self.dir):
            self.assertTrue(deploy_data.configured())
            self.assertEqual(deploy_data.current(), (None, deploy_data.UNREADABLE))

    def test_nothing_is_written_for_a_wrong_key(self) -> None:
        out = self.dir / "site"
        with self.assertRaises(ValueError):
            BUILD.build((ROOT / "README.md").read_bytes(),
                        base64.b64encode(os.urandom(32)).decode(), ROOT, out)
        self.assertFalse(out.exists())

    def test_a_link_in_the_app_code_is_refused(self) -> None:
        key = os.urandom(32)
        blob = EMPTY.build(key, "0" * 40)[1]["2-latest"]
        app = self.dir / "app"
        shutil.copytree(ROOT / "src", app / "src", ignore=shutil.ignore_patterns("__pycache__"))
        for link in (app / "requirements.txt", app / "src" / "linked.py"):
            link.symlink_to(ROOT / "README.md")
            with self.assertRaisesRegex(ValueError, "symlink"):
                BUILD.build(blob, base64.b64encode(key).decode(), app, self.dir / "site")
            self.assertFalse((self.dir / "site").exists())
            link.unlink()

    def test_the_deployment_only_moves_forward(self) -> None:
        key = os.urandom(32)
        text = base64.b64encode(key).decode()
        made = EMPTY.build(key, "0" * 40)[1]  # packed seconds apart, by the machine's clock
        BUILD.build(made["2-latest"], text, ROOT, self.dir / "now")
        deployed = (self.dir / "now" / "private_data" / "bundle.signed").read_bytes()
        with self.assertRaises(BUILD.bundle.StaleBundle):
            BUILD.build(made["1-earlier"], text, ROOT, self.dir / "older", deployed)
        self.assertFalse((self.dir / "older").exists())
        BUILD.build(made["2-latest"], text, ROOT, self.dir / "same", deployed)

    def test_a_built_deployment_is_opened_and_asks_for_nothing(self) -> None:
        from streamlit.testing.v1 import AppTest

        from lotto_studio.ui import local_data

        key = os.urandom(32)
        blob = EMPTY.build(key, "0" * 40)[1]["2-latest"]  # no draws in it (D-087)
        out = self.dir / "site"
        BUILD.build(blob, base64.b64encode(key).decode(), ROOT, out)
        self.assertEqual(sorted(p.name for p in out.iterdir()),
                         [".streamlit", "private_data", "requirements.txt", "src",
                          "streamlit_app.py"] if (ROOT / ".streamlit").is_dir() else
                         ["private_data", "requirements.txt", "src", "streamlit_app.py"])
        with mock.patch.object(deploy_data, "DIR", out / "private_data"):
            opened, problem = deploy_data.current()
            self.assertEqual(problem, "")
            self.assertIsNotNone(opened)
            self.assertIn("沒有任何期別", local_data.current("L").problem)
            app = AppTest.from_string(
                f"import sys; sys.path.insert(0, {str(ROOT / 'src')!r})\n"
                "from lotto_studio.ui import app\napp.main()\n", default_timeout=90).run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(len(app.text_input), 1)  # the seed only: no token or key box

    def test_no_credential_is_read_by_the_app_side(self) -> None:
        source = (ROOT / "src" / "lotto_studio" / "ui" / "deploy_data.py").read_text("utf-8")
        for word in ("os.environ", "st.secrets", "LOTTO_BUNDLE_KEY"):
            self.assertNotIn(word, source)


if __name__ == "__main__":
    unittest.main()

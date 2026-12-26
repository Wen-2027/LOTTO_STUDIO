"""D-097: the private deployment holds one signed file and the app needs no credential.

Draw data is never made up (D-089): the only bundle here has no draws at all
(scripts/empty_bundle.py, D-087) and its key comes from the real generator.
"""
from __future__ import annotations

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

from lotto_studio.data import bundle  # noqa: E402
from lotto_studio.data.githubstore import BUNDLE_NAME, DEPLOY_NAME  # noqa: E402
from lotto_studio.ui import deploy_data  # noqa: E402


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


EMPTY = load("empty_bundle", ROOT / "scripts" / "empty_bundle.py")


class DeployDataTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.file = self.dir / "draws.signed"

    def opened(self, content: bytes):
        self.file.write_bytes(content)
        with mock.patch.object(deploy_data, "FILE", self.file):
            self.assertTrue(deploy_data.configured())
            return deploy_data.current()

    def test_the_public_repository_carries_no_deployment_data(self) -> None:
        self.assertFalse(deploy_data.configured())
        self.assertIn("private_data/", (ROOT / ".gitignore").read_text("utf-8").split())
        self.assertEqual(ROOT / DEPLOY_NAME, deploy_data.FILE)  # the NAS writes what is read
        self.assertNotEqual(DEPLOY_NAME, BUNDLE_NAME)

    def test_the_deploy_file_is_the_bundle_without_the_key(self) -> None:
        key = os.urandom(32)
        blob = EMPTY.build(key, "0" * 40)[1]["2-latest"]  # no draws in it (D-087)
        content = bundle.deploy_file(blob, key)
        self.assertNotIn(key, content)
        self.assertNotIn(bundle.base64.b64encode(key), content)
        opened, problem = self.opened(content)
        self.assertEqual((problem, opened.created_at),
                         ("", bundle.unpack(blob, key, deploy_data.FLOOR).created_at))
        flipped = content[:-1] + bytes([content[-1] ^ 1])
        self.assertEqual(self.opened(flipped), (None, deploy_data.UNREADABLE))

    def test_a_file_that_is_not_a_deploy_file_is_refused(self) -> None:
        self.assertEqual(self.opened((ROOT / "README.md").read_bytes()),
                         (None, deploy_data.UNREADABLE))
        key = os.urandom(32)
        blob = EMPTY.build(key, "0" * 40)[1]["2-latest"]
        with self.assertRaises(bundle.AuthenticationFailed):
            bundle.deploy_file(blob, os.urandom(32))
        with self.assertRaises(bundle.BundleError):
            bundle.deploy_file(bundle.UNSIGNED_HEADER + blob[len(bundle.HEADER):], key)

    def test_the_app_reads_it_and_asks_for_nothing(self) -> None:
        from streamlit.testing.v1 import AppTest

        from lotto_studio.ui import local_data

        key = os.urandom(32)
        self.file.write_bytes(bundle.deploy_file(EMPTY.build(key, "0" * 40)[1]["2-latest"], key))
        with mock.patch.object(deploy_data, "FILE", self.file):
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

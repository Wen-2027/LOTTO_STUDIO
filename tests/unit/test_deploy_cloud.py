"""D-097, D-101: one signed file; nothing to type, and the app never holds the bundle key.

Draw data is never made up (D-089): the only bundle here has no draws at all
(scripts/empty_bundle.py, D-087) and its key comes from the real generator.
The file checks run past the Owner check of T-132 by replacing that one function; OwnerGateTest
runs the real one. A verified log-in is not tested: it would need a made-up identity.
"""
from __future__ import annotations

import ast
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.data import bundle, githubstore  # noqa: E402
from lotto_studio.data.githubstore import BUNDLE_NAME, DEPLOY_NAME  # noqa: E402
from lotto_studio.ui import deploy_data, owner_gate  # noqa: E402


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
        verified = mock.patch.object(owner_gate, "refusal", return_value="")
        verified.start()
        self.addCleanup(verified.stop)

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
            self.assertEqual(len(app.text_input), 0)
            app.segmented_control(key="w_page").set_value("設定").run()
            self.assertEqual(len(app.text_input), 1)  # the seed only: no token or key box

    def test_the_app_side_never_holds_the_key_and_only_reads(self) -> None:
        source = (ROOT / "src" / "lotto_studio" / "ui" / "deploy_data.py").read_text("utf-8")
        for word in ("os.environ", "LOTTO_BUNDLE_KEY", "LOTTO_STUDIO_BUNDLE", "GitHubWriter"):
            self.assertNotIn(word, source)
        store = (ROOT / "src" / "lotto_studio" / "data" / "githubstore.py").read_text("utf-8")
        reader = store[store.index("class GitHubReader"):]
        for word in ("PUT", "POST", "PATCH", "DELETE"):
            self.assertNotIn(word, reader)
        self.assertEqual(githubstore.RAW, "application/vnd.github.raw+json")

    def test_without_a_file_or_secrets_nothing_is_configured(self) -> None:
        with mock.patch.object(deploy_data, "FILE", self.file.with_name("absent")):
            self.assertFalse(deploy_data.configured())


class NoPlaintextWriteTest(unittest.TestCase):
    """T-146: settings left by an earlier deploy-on write nothing unencrypted."""

    def test_publish_says_the_setting_is_ignored(self) -> None:
        """Real command on an empty directory. Without a token it fails before any request."""
        env = {**os.environ, "LOTTO_STUDIO_BUNDLE_REPO": githubstore.CODE_REPO,
               "LOTTO_STUDIO_BUNDLE_WRITE_TOKEN": "",
               "LOTTO_STUDIO_DEPLOY_REPO": githubstore.CODE_REPO, "PYTHONIOENCODING": "utf-8"}
        with tempfile.TemporaryDirectory() as tmp:
            done = subprocess.run(
                [sys.executable, "-B", str(ROOT / "scripts" / "data_cli.py"), "--data-dir", tmp,
                 "publish", "--github"], env=env, capture_output=True, encoding="utf-8",
                timeout=120)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("部署庫設定已忽略", done.stderr)

    def test_the_command_has_no_way_to_write_the_deploy_file(self) -> None:
        """Static: publish_cmd names no deploy store and hands publish() none."""
        source = (ROOT / "scripts" / "data_cli.py").read_text("utf-8")
        self.assertNotIn("DEPLOY_NAME", source)
        self.assertNotIn("LOTTO_STUDIO_DEPLOY_TOKEN", source)
        calls = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)
                 and ast.unparse(n.func) == "publishing.publish"]
        self.assertEqual([(len(n.args), n.keywords) for n in calls], [(6, [])])


class OwnerGateTest(unittest.TestCase):
    """T-132: with the real check, the dormant path reads and shows nothing."""

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.file = self.dir / "draws.signed"

    def untouched(self):
        off = AssertionError("nothing may be read")
        return (mock.patch.object(deploy_data, "_fetched", side_effect=off),
                mock.patch.object(bundle, "open_deploy", side_effect=off),
                mock.patch.object(Path, "read_bytes", side_effect=off))

    def test_neither_the_file_nor_the_repository_is_read(self) -> None:
        key = os.urandom(32)
        self.file.write_bytes(bundle.deploy_file(EMPTY.build(key, "0" * 40)[1]["2-latest"], key))
        self.assertIs(owner_gate.ENABLED, False)
        for file in (self.file, self.file.with_name("absent")):  # file, then token fetch
            fetched, opened, read = self.untouched()
            with mock.patch.object(deploy_data, "FILE", file), fetched, opened, read:
                self.assertEqual(deploy_data.current(), (None, owner_gate.NOT_ENABLED))

    def test_the_app_shows_no_data(self) -> None:
        from streamlit.testing.v1 import AppTest

        from lotto_studio.ui import local_data

        key = os.urandom(32)
        self.file.write_bytes(bundle.deploy_file(EMPTY.build(key, "0" * 40)[1]["2-latest"], key))
        with mock.patch.object(deploy_data, "FILE", self.file):
            self.assertEqual(local_data.current("L").problem, owner_gate.NOT_ENABLED)
            self.assertEqual(local_data.current_health("P").problem, owner_gate.NOT_ENABLED)
            app = AppTest.from_string(
                f"import sys; sys.path.insert(0, {str(ROOT / 'src')!r})\n"
                "from lotto_studio.ui import app\napp.main()\n", default_timeout=90).run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(len(app.text_input), 0)

    def test_the_check_refuses_by_default_and_on_anything_missing(self) -> None:
        with mock.patch.object(owner_gate, "st", None):  # disabled: nothing is even looked at
            self.assertEqual(owner_gate.refusal(), owner_gate.NOT_ENABLED)
        with mock.patch.object(owner_gate, "ENABLED", True):
            self.assertEqual(owner_gate.refusal(), owner_gate.INCOMPLETE)  # no settings here
            with mock.patch.object(owner_gate, "st", None):  # an error inside
                self.assertEqual(owner_gate.refusal(), owner_gate.NOT_OWNER)


if __name__ == "__main__":
    unittest.main()

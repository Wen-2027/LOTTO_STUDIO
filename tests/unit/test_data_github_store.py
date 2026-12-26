"""The GitHub store, the parts readable without any server or token (D-089).

Static reads of the shipped files and one real import in a child process. The fake GitHub,
its tokens and repository names are preserved, not run, under the pending register.
"""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "deploy" / "nas"))

import nas_run  # noqa: E402

from lotto_studio.data import githubstore  # noqa: E402


class StoreTest(unittest.TestCase):
    def test_host_is_fixed_and_settings_are_checked_before_any_request(self) -> None:
        source = Path(githubstore.__file__).read_text("utf-8")
        self.assertIn('API = "https://api.github.com"', source)
        self.assertNotIn("environ", source)


class NasPublishTest(unittest.TestCase):
    def test_publishing_needs_only_what_the_nas_installs(self) -> None:
        blocked = ("streamlit", "httpx", "authlib", "pyarrow", "altair", "requests")
        script = (
            "import sys\n"
            f"sys.modules.update(dict.fromkeys({blocked!r}))  # importing them now fails\n"
            f"sys.path.insert(0, {str(ROOT / 'src')!r})\n"
            "import lotto_studio.data.githubstore\n")
        done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        for name in ("cryptography", "cffi", "pycparser"):
            self.assertIn(name, nas_run.DATA_PACKAGES)


class ComposeTest(unittest.TestCase):
    def test_publish_settings_are_optional_and_hold_no_value(self) -> None:
        text = (ROOT / "deploy" / "nas" / "compose.yml").read_text("utf-8")
        for name in ("LOTTO_STUDIO_BUNDLE_REPO", "LOTTO_STUDIO_BUNDLE_WRITE_TOKEN",
                     "LOTTO_BUNDLE_KEY"):
            self.assertIn(f"{name}: ${{{name}:-}}", text)


if __name__ == "__main__":
    unittest.main()

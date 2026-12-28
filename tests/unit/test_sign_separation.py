"""T-130: the version 5 development package and that it is not enabled.

No draw data (D-089): bundles hold the header-only files of scripts/empty_bundle.py, keys come
from the real generators at run time, the commit is this checkout's and every time is the clock's.
"""
from __future__ import annotations

import base64
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402

from lotto_studio.data import bundle, bundle5  # noqa: E402
from lotto_studio.data.reader import MemoryFloor  # noqa: E402

SPEC = importlib.util.spec_from_file_location("empty_bundle", ROOT / "scripts" / "empty_bundle.py")
EMPTY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EMPTY)
MEMBERS = dict.fromkeys(bundle.MEMBERS, EMPTY.MEMBER)
SHA = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True,
                     text=True).stdout.strip()


def plain_of(blob: bytes, key: bytes) -> bytes:
    start = len(bundle.HEADER) + bundle.NONCE_BYTES
    return AESGCM(key).decrypt(blob[len(bundle.HEADER):start], blob[start:],
                               blob[:len(bundle.HEADER)])


class Keys(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.key = os.urandom(bundle.KEY_BYTES)

    def signer(self, name: str = "sign.key"):
        bundle5.create_sign_key(self.dir / name)
        return bundle5.load_sign_key(self.dir / name)

    def pinned(self, *signers):
        return mock.patch.object(bundle5, "PINNED", tuple(map(bundle5.public_text, signers)))


class VersionFiveTest(Keys):
    def test_nothing_is_pinned_so_everything_is_refused(self) -> None:
        self.assertEqual(bundle5.PINNED, ())
        floor = bundle.now_utc()
        blob = bundle5.pack(self.signer(), MEMBERS, SHA, self.key)
        with self.assertRaisesRegex(bundle.BadKey, "no usable verify key"):
            bundle5.unpack(blob, self.key, floor)

    def test_the_pinned_key_opens_it_and_the_bundle_key_alone_forges_nothing(self) -> None:
        signer, other = self.signer(), self.signer("other.key")
        floor = bundle.now_utc()
        blob = bundle5.pack(signer, MEMBERS, SHA, self.key)
        forged = bundle5.pack(other, MEMBERS, SHA, self.key)  # a holder of the bundle key
        old = bundle.pack(MEMBERS, SHA, self.key)
        with self.pinned(signer):
            self.assertEqual(bundle5.unpack(blob, self.key, floor).members, MEMBERS)
            with self.assertRaises(bundle.BadSignature):
                bundle5.unpack(forged, self.key, floor)
            with self.assertRaisesRegex(bundle.BundleError, "not a version 5"):
                bundle5.unpack(old, self.key, floor)
            with self.assertRaises(bundle.BadSignature):  # no falling back past the header
                bundle5.open_plain(plain_of(old, self.key), floor)
            with self.assertRaises(bundle.AuthenticationFailed):
                bundle5.unpack(blob[:-1] + bytes([blob[-1] ^ 1]), self.key, floor)

    def test_a_pinned_or_signing_key_made_from_the_bundle_key_is_refused(self) -> None:
        signer, floor = self.signer(), bundle.now_utc()
        blob = bundle5.pack(signer, MEMBERS, SHA, self.key)
        with mock.patch.object(bundle5, "PINNED", (bundle.verify_key(self.key),)):
            with self.assertRaisesRegex(bundle.BadKey, "comes from the bundle key"):
                bundle5.unpack(blob, self.key, floor)
        with self.assertRaisesRegex(bundle.BadKey, "comes from the bundle key"):
            bundle5.pack(bundle._signing_key(self.key), MEMBERS, SHA, self.key)

    def test_two_keys_for_a_change_and_no_more(self) -> None:
        old, new, third = self.signer("a"), self.signer("b"), self.signer("c")
        floor = bundle.now_utc()
        blobs = [bundle5.pack(s, MEMBERS, SHA, self.key) for s in (old, new)]
        with self.pinned(old, new):
            for blob in blobs:
                bundle5.unpack(blob, self.key, floor)
        with self.pinned(old, new, third), self.assertRaises(bundle.BadKey):
            bundle5.unpack(blobs[0], self.key, floor)

    def test_an_older_bundle_does_not_come_back(self) -> None:
        signer = self.signer()
        minimum = bundle.now_utc()
        earlier = bundle5.pack(signer, MEMBERS, SHA, self.key)
        time.sleep(EMPTY.GAP_SECONDS)
        latest = bundle5.pack(signer, MEMBERS, SHA, self.key)
        with self.pinned(signer), mock.patch.object(MemoryFloor, "newest", ""):
            floor = MemoryFloor(minimum)
            floor.advance(bundle5.unpack(latest, self.key, floor.read()).created_at)
            with self.assertRaises(bundle.StaleBundle):
                bundle5.unpack(earlier, self.key, floor.read())

    def test_the_readers_in_use_refuse_version_five(self) -> None:
        signer, floor = self.signer(), bundle.now_utc()
        blob = bundle5.pack(signer, MEMBERS, SHA, self.key)
        with self.assertRaisesRegex(bundle.BundleError, "supported version"):
            bundle.unpack(blob, self.key, floor)
        start = len(bundle5.HEADER) + bundle.NONCE_BYTES
        plain = AESGCM(self.key).decrypt(blob[len(bundle5.HEADER):start], blob[start:],
                                         bundle5.HEADER)
        with self.assertRaises(bundle.BadSignature):  # even with the right public key
            bundle.open_plain(plain, signer.public_key().public_bytes_raw(), floor)


class SignKeyTest(Keys):
    def test_the_file_is_private_new_and_strict(self) -> None:
        path = self.dir / "sign.key"
        public = bundle5.create_sign_key(path)
        self.assertEqual(bundle5.public_text(bundle5.load_sign_key(path)), public)
        with self.assertRaises(FileExistsError):
            bundle5.create_sign_key(path)
        other = self.dir / "not.key"
        shutil.copyfile(ROOT / "README.md", other)
        other.chmod(0o600)
        with self.assertRaises(bundle.BadKey):
            bundle5.load_sign_key(other)
        if os.name == "posix":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            path.chmod(0o640)
            with self.assertRaisesRegex(bundle.BadKey, "open to others"):
                bundle5.load_sign_key(path)

    def test_the_command_prints_the_public_key_only(self) -> None:
        def run(*args: str):
            return subprocess.run(
                [sys.executable, "-I", "-B", str(ROOT / "scripts" / "sign_key.py"), *args],
                capture_output=True, text=True, encoding="utf-8", errors="replace")

        path = self.dir / "sign.key"
        made = run("new", str(path))
        shown = run("public", str(path))
        self.assertEqual((made.returncode, shown.returncode), (0, 0))
        self.assertEqual(made.stdout, shown.stdout)
        private = base64.b64decode(path.read_bytes())
        output = made.stdout + made.stderr + shown.stdout + shown.stderr
        for form in (base64.b64encode(private).decode(), private.hex()):
            self.assertFalse(form in output, "the private key was printed")  # never echo it
        self.assertEqual(run("new", str(path)).returncode, 1)
        inside = ROOT / "sign.key"
        self.assertEqual(run("new", str(inside)).returncode, 2)
        self.assertFalse(inside.exists())


class NotEnabledTest(unittest.TestCase):
    def test_no_product_code_reaches_the_package(self) -> None:
        """Static: the default path is the one before T-130."""
        imports = re.compile(r"^\s*(?:from|import)\b[^\n]*\bbundle5\b", re.MULTILINE)
        files = [ROOT / "streamlit_app.py", *(path for folder in ("src", "scripts", "deploy", "tools")
                                              for path in (ROOT / folder).rglob("*.py"))]
        self.assertEqual([path.name for path in files if imports.search(path.read_text("utf-8"))],
                         ["sign_key.py"])
        self.assertNotIn("LSBUNDLE\\x05",
                         (ROOT / "src" / "lotto_studio" / "ui" / "remote.js").read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()

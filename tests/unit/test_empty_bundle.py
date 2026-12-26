"""scripts/empty_bundle.py (D-087 item 1). No draw record anywhere: every file here is
the canonical header alone, and the keys are random or made-up."""
from __future__ import annotations

import base64
import contextlib
import io
import os
import socket
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import pandas as pd
import streamlit as st
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import empty_bundle  # noqa: E402
from lotto_studio.data import blobstore, bundle, draws, publish, reader  # noqa: E402
from lotto_studio.ui import local_data, remote  # noqa: E402

NOW = datetime.now(timezone.utc)  # the app's checks use the machine's clock
KEY = bytes(range(32))  # test key only


def plain_of(blob: bytes, key: bytes = KEY) -> bytes:
    """What remote.js would send."""
    head, start = len(bundle.HEADER), len(bundle.HEADER) + bundle.NONCE_BYTES
    return AESGCM(key).decrypt(blob[head:start], blob[start:], blob[:head])


class FilesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.minimum, self.files = empty_bundle.build(KEY, NOW)

    def test_members_are_the_real_header_and_nothing_else(self) -> None:
        opened = bundle.unpack(self.files["1-valid"], KEY, self.minimum)
        self.assertEqual(set(opened.members), set(bundle.MEMBERS))
        written = pd.DataFrame(columns=list(draws.CANONICAL)).to_csv(index=False)
        for content in opened.members.values():
            self.assertEqual(content.decode(), written.replace(os.linesep, "\n"))
            self.assertTrue(draws.load_canonical(content).empty)
        self.assertEqual(opened.sources, ())
        self.assertEqual(empty_bundle.FILE_NAME, blobstore.BUNDLE_NAME)

    def test_each_file_fails_for_its_own_reason_only(self) -> None:
        for name, error in (("2-tampered", bundle.AuthenticationFailed),
                            ("3-bad-signature", bundle.BadSignature),
                            ("5-expired", bundle.StaleBundle),
                            ("6-future", bundle.FutureBundle),
                            ("7-wrong-version", bundle.BundleError)):
            with self.subTest(name), self.assertRaises(error) as caught:
                bundle.unpack(self.files[name], KEY, self.minimum)
            self.assertIs(type(caught.exception), error)
        older = bundle.unpack(self.files["4-older"], KEY, self.minimum)
        newer = bundle.unpack(self.files["1-valid"], KEY, self.minimum)
        self.assertLess(older.created_at, newer.created_at)

    def test_app_answers_as_the_usage_section_says(self) -> None:
        env = {remote.REPO_ENV_VAR: "made-up-owner/made-up-data",
               remote.MIN_TIME_ENV_VAR: self.minimum,
               remote.VERIFY_KEY_ENV_VAR: bundle.verify_key(KEY)}
        state: dict = {}

        def send(name: str) -> str:
            plain = plain_of(self.files[name])
            remote.receive({"plain": base64.b64encode(plain).decode(), "late": 0})
            return remote.current()[2]

        with mock.patch.dict(os.environ, env), mock.patch.object(st, "session_state", state), \
                mock.patch.object(st.secrets, "load_if_toml_exists", return_value=False), \
                mock.patch.object(reader.MemoryFloor, "newest", ""):
            self.assertEqual(send("4-older"), "")  # accepted before anything newer
            self.assertEqual(send("1-valid"), "")
            for game in ("L", "P"):
                self.assertEqual(local_data.current(game).problem, "資料檔沒有任何期別。")
                self.assertEqual(local_data.current_health(game).problem,
                                 "資料檔沒有任何期別。")
            self.assertEqual(send("4-older"), remote.REFUSALS["StaleBundle"])
            self.assertEqual(send("3-bad-signature"), remote.REFUSALS["BadSignature"])
            self.assertEqual(send("5-expired"), remote.REFUSALS["StaleBundle"])
            self.assertEqual(send("6-future"), remote.REFUSALS["FutureBundle"])

    def test_publish_still_refuses_zero_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            for name in bundle.MEMBERS:
                (data / name).parent.mkdir(exist_ok=True)
                (data / name).write_bytes(empty_bundle.MEMBER)
            store = blobstore.DirectoryStore(data / "store")
            with self.assertRaises(publish.TransferDenied):
                publish.publish(data, store, base64.b64encode(KEY).decode(), "0" * 40)
            self.assertIsNone(store.get())


class ScriptTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)

    def run_script(self, out: Path) -> tuple[int, str]:
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            return empty_bundle.main(["--out", str(out)]), text.getvalue()

    def test_writes_the_layout_without_network_or_production_key(self) -> None:
        refuse = mock.Mock(side_effect=AssertionError("network used"))
        with mock.patch.object(socket, "socket", refuse), \
                mock.patch.object(socket, "create_connection", refuse), \
                mock.patch.dict(os.environ, {"LOTTO_BUNDLE_KEY": base64.b64encode(KEY).decode()}):
            code, printed = self.run_script(self.temp / "out")
            again = self.run_script(self.temp / "second")[0]
        self.assertEqual((code, again), (0, 0))
        out = self.temp / "out"
        self.assertEqual({p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()},
                         {"app-settings.toml", "test-keys.txt",
                          *(f"{n}/draws.lsbundle" for n in empty_bundle.build(KEY, NOW)[1])})
        keys, other = ([line.split("：")[1] for line in
                        (d / "test-keys.txt").read_text("utf-8").splitlines()[1:]]
                       for d in (out, self.temp / "second"))
        self.assertEqual(len({*keys, *other, base64.b64encode(KEY).decode()}), 5)
        for secret in keys:
            self.assertNotIn(secret, printed + (out / "app-settings.toml").read_text("utf-8"))
        key = bundle.parse_key(keys[0])
        settings = (out / "app-settings.toml").read_text("utf-8")
        self.assertIn(bundle.verify_key(key), settings)
        minimum = settings.split('MIN_TIME = "')[1].split('"')[0]
        bundle.unpack((out / "1-valid" / "draws.lsbundle").read_bytes(), key, minimum)

    def test_refuses_a_used_directory_or_a_repository(self) -> None:
        used = self.temp / "used"
        used.mkdir()
        (used / "keep").write_text("x")
        (self.temp / "clone" / ".git").mkdir(parents=True)
        for out in (used, used / "keep", self.temp / "clone" / "out",
                    ROOT / "not-made-by-this-test"):
            with self.subTest(out.name):
                self.assertEqual(self.run_script(out)[0], 2)
        self.assertEqual(sorted(p.name for p in used.iterdir()), ["keep"])
        self.assertFalse((self.temp / "clone" / "out").exists())
        self.assertFalse((ROOT / "not-made-by-this-test").exists())


if __name__ == "__main__":
    unittest.main()

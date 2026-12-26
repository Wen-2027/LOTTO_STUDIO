"""scripts/empty_bundle.py (D-087 item 1) under D-089: header-only files, keys from the
generator, the machine's clock, this checkout's commit and altered bytes of real output.
Nothing stands in for a repository, a token, a session or an answer. A bundle dated ahead
cannot be made this way: that refusal is not measured here."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "empty_bundle.py"
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import empty_bundle  # noqa: E402
from lotto_studio.data import blobstore, bundle, draws, publish, reader  # noqa: E402
from lotto_studio.data.store import now_utc  # noqa: E402
from lotto_studio.ui import local_data  # noqa: E402

# socket events of the script's own process end it: it has no business with any
NO_NETWORK = """
import runpy, sys
def hook(event, args):
    if event.startswith("socket."):
        raise SystemExit("network used: " + event)
sys.addaudithook(hook)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def head_commit() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout.strip()


class FilesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.key = os.urandom(bundle.KEY_BYTES)
        cls.minimum, cls.files = empty_bundle.build(cls.key, head_commit())

    def opened(self, name: str, not_before: str = "") -> bundle.Bundle:
        return bundle.unpack(self.files[name], self.key, not_before or self.minimum)

    def test_members_are_the_header_and_nothing_else(self) -> None:
        opened = self.opened("2-latest")
        self.assertEqual(set(opened.members), set(bundle.MEMBERS))
        for content in opened.members.values():
            self.assertEqual(content, (",".join(draws.CANONICAL) + "\n").encode())
            self.assertTrue(draws.load_canonical(content).empty)
        self.assertEqual(opened.sources, ())
        self.assertEqual(empty_bundle.FILE_NAME, blobstore.BUNDLE_NAME)

    def test_times_are_the_clock_and_the_two_packs_are_apart(self) -> None:
        earlier, latest = (self.opened(n).created_at for n in ("1-earlier", "2-latest"))
        self.assertLessEqual(self.minimum, earlier)
        self.assertLess(earlier, latest)
        self.assertLessEqual(latest, now_utc())

    def test_altered_bytes_are_each_refused_for_their_own_reason(self) -> None:
        for name, error in (("3-tampered", bundle.AuthenticationFailed),
                            ("4-bad-signature", bundle.BadSignature),
                            ("5-wrong-version", bundle.BundleError)):
            with self.subTest(name):
                self.assertNotEqual(self.files[name], self.files["2-latest"])
                self.assertEqual(len(self.files[name]), len(self.files["2-latest"]))
                with self.assertRaises(error) as caught:
                    self.opened(name)
                self.assertIs(type(caught.exception), error)

    def test_earlier_pack_is_a_replay_once_the_later_one_was_accepted(self) -> None:
        self.addCleanup(setattr, reader.MemoryFloor, "newest", reader.MemoryFloor.newest)
        floor = reader.MemoryFloor(self.minimum)
        self.opened("1-earlier", floor.read())  # above the minimum: nothing else stops it
        floor.advance(self.opened("2-latest", floor.read()).created_at)
        with self.assertRaises(bundle.StaleBundle):
            self.opened("1-earlier", floor.read())

    def test_a_minimum_set_afterwards_expires_the_bundle(self) -> None:
        time.sleep(1.1)  # the clock's next whole second
        with self.assertRaises(bundle.StaleBundle):
            self.opened("2-latest", now_utc())

    def test_app_reader_finds_no_period(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            for name, content in self.opened("2-latest").members.items():
                (Path(temp) / name).parent.mkdir(exist_ok=True)
                (Path(temp) / name).write_bytes(content)
            for game in ("L", "P"):
                self.assertEqual(local_data.load(temp, game).problem, "資料檔沒有任何期別。")
                self.assertEqual(local_data.load_health(temp, game).problem,
                                 "資料檔沒有任何期別。")
            store = blobstore.DirectoryStore(Path(temp) / "store")
            key = empty_bundle._text(self.key)
            with self.assertRaises(publish.TransferDenied):  # publish() keeps refusing
                publish.publish(Path(temp), store, key, head_commit())
            self.assertIsNone(store.get())


class ScriptTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)

    def run_script(self, out: Path, code_ref: str = "", **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-c", NO_NETWORK, str(SCRIPT), "--out", str(out),
             "--code-ref", code_ref or head_commit()], capture_output=True, encoding="utf-8",
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", **env))

    def test_writes_the_layout_without_network_or_the_key_in_the_environment(self) -> None:
        held = empty_bundle._text(os.urandom(bundle.KEY_BYTES))
        out, second = self.temp / "out", self.temp / "second"
        first = self.run_script(out, LOTTO_BUNDLE_KEY=held)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(self.run_script(second, LOTTO_BUNDLE_KEY=held).returncode, 0)
        self.assertEqual(
            {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()},
            {"app-settings.toml", "test-keys.txt",
             *(f"{n}/draws.lsbundle" for n in ("1-earlier", "2-latest", "3-tampered",
                                              "4-bad-signature", "5-wrong-version"))})
        keys, others = ([line.split("：")[1] for line in
                         (d / "test-keys.txt").read_text("utf-8").splitlines()[1:]]
                        for d in (out, second))
        self.assertEqual(len({held, *keys, *others}), 5)
        settings = (out / "app-settings.toml").read_text("utf-8")
        for secret in keys:
            self.assertNotIn(secret, first.stdout + first.stderr + settings)
        key = bundle.parse_key(keys[0])
        self.assertIn(bundle.verify_key(key), settings)
        minimum = settings.split('MIN_TIME = "')[1].split('"')[0]
        opened = bundle.unpack((out / "2-latest" / "draws.lsbundle").read_bytes(), key, minimum)
        self.assertEqual(opened.code_sha, head_commit())

    def test_refuses_a_used_directory_a_repository_or_a_short_commit(self) -> None:
        used, clone = self.temp / "used", self.temp / "clone"
        used.mkdir()
        (used / "keep").write_bytes(b"")
        subprocess.run(["git", "init", "-q", str(clone)], check=True, capture_output=True)
        for out in (used, used / "keep", clone / "out", ROOT / "not-made-by-this-test"):
            with self.subTest(out.name):
                self.assertEqual(self.run_script(out).returncode, 2)
        self.assertEqual(self.run_script(self.temp / "short", "c41e87f").returncode, 2)
        self.assertEqual(sorted(p.name for p in used.iterdir()), ["keep"])
        for out in (clone / "out", ROOT / "not-made-by-this-test", self.temp / "short"):
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()

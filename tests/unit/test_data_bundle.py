"""Encrypted bundle, directory store and the deny-by-default publish step (T-75).

Every input is MADE UP: period years 999, invented source ids ("abstract-..."),
formula-generated numbers, fixed fake keys and commit ids. None of it is a draw
record, and files exist only in temporary directories. Registered source ids appear
only as labels on these made-up rows, to prove that they are refused.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import pandas as pd
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))

import data_cli  # noqa: E402
from lotto_studio.data import blobstore, bundle, draws, publish, quality  # noqa: E402

KEY = bytes(range(32))  # test key only
KEY_TEXT = base64.b64encode(KEY).decode()
SHA = "0123456789" * 4
WHEN = "2001-01-01T00:00:00Z"
L_NAME, P_NAME = bundle.MEMBERS
FAKE = {L_NAME: b"made-up L\n", P_NAME: b"made-up P\n"}


def made_up_csv(game: str, sources: tuple[str, ...] = ("abstract-test",)) -> bytes:
    """One canonical row per source id."""
    rows = []
    for seq, _ in enumerate(sources, start=1):
        rows.append((f"999{seq:06d}", (date(2001, 1, 1) + timedelta(days=seq)).isoformat(),
                     *(str(seq + k) for k in range(6)), "8"))
    columns = ["period", "draw_date", *draws.MAIN, "extra"]
    table = pd.DataFrame(rows, columns=columns, dtype="string")
    frame = draws.normalise(table, game, {c: c for c in columns}, "%Y-%m-%d", "x", WHEN)
    frame["source_id"] = list(sources)
    return frame.to_csv(index=False).encode()


def cleared(blob: bytes) -> publish.ClearedBundle:
    """Reaches for the private seal: only to test how a store writes."""
    return publish.ClearedBundle(blob, publish._SEAL)


def seal(plain: bytes) -> bytes:
    """A genuinely encrypted bundle around any plaintext."""
    nonce = bytes(12)
    return bundle.HEADER + nonce + AESGCM(KEY).encrypt(nonce, plain, bundle.HEADER)


def forged(change=lambda manifest: None, body: bytes = FAKE[L_NAME] + FAKE[P_NAME]) -> bytes:
    manifest = {"created_at": WHEN, "code_sha": SHA, "members": [
        {"name": n, "size": len(FAKE[n]), "sha256": hashlib.sha256(FAKE[n]).hexdigest()}
        for n in bundle.MEMBERS]}
    change(manifest)
    text = json.dumps(manifest).encode()
    return seal(len(text).to_bytes(4, "big") + text + body)


class BundleTest(unittest.TestCase):
    def refused(self, blob: bytes, reason: str, key: bytes = KEY) -> None:
        with self.assertRaisesRegex(bundle.BundleError, reason):
            bundle.unpack(blob, key)

    def test_round_trip(self) -> None:
        blob = bundle.pack(FAKE, SHA, KEY, WHEN)
        self.assertEqual(bundle.unpack(blob, KEY), bundle.Bundle(WHEN, SHA, FAKE))
        self.assertNotIn(b"made-up", blob)
        self.assertNotEqual(blob, bundle.pack(FAKE, SHA, KEY, WHEN))  # fresh nonce
        self.assertEqual(bundle.unpack(forged(), KEY).members, FAKE)  # the helper is valid

    def test_any_changed_byte_is_refused(self) -> None:
        blob = bundle.pack(FAKE, SHA, KEY, WHEN)
        for index in range(len(blob)):
            changed = blob[:index] + bytes([blob[index] ^ 1]) + blob[index + 1:]
            with self.subTest(index=index), self.assertRaises(bundle.BundleError):
                bundle.unpack(changed, KEY)

    def test_wrong_key_and_bad_keys(self) -> None:
        blob = bundle.pack(FAKE, SHA, KEY, WHEN)
        self.refused(blob, "authentication failed", bytes(32))
        for bad in (b"", bytes(16), bytes(31), bytes(33)):
            with self.subTest(length=len(bad)):
                self.refused(blob, "key must be", bad)
        self.assertEqual(bundle.parse_key(KEY_TEXT + "\n"), KEY)
        for text in ("", "not base64!", base64.b64encode(bytes(16)).decode()):
            with self.subTest(text=text), self.assertRaises(bundle.BundleError):
                bundle.parse_key(text)

    def test_every_truncation_and_extension_is_refused(self) -> None:
        blob = bundle.pack(FAKE, SHA, KEY, WHEN)
        for length in range(len(blob)):
            with self.subTest(length=length), self.assertRaises(bundle.BundleError):
                bundle.unpack(blob[:length], KEY)
        with self.assertRaises(bundle.BundleError):
            bundle.unpack(blob + b"\0", KEY)

    def test_size_limits(self) -> None:
        self.refused(bytes(bundle.MAX_BUNDLE + 1), "too large")
        big = FAKE | {L_NAME: bytes(bundle.MAX_MEMBER + 1)}
        with self.assertRaisesRegex(bundle.BundleError, "too large"):
            bundle.pack(big, SHA, KEY, WHEN)
        self.refused(forged(lambda m: m["members"][0].update(size=bundle.MAX_MEMBER + 1)),
                     "bad member size")
        self.refused(seal((bundle.MAX_MANIFEST + 1).to_bytes(4, "big") + bytes(8000)),
                     "bad manifest length")

    def test_created_at_must_be_a_real_time(self) -> None:
        for bad in ("9999-99-99T99:99:99Z", "2001-02-29T00:00:00Z", "2001-01-01T24:00:00Z",
                    "2001-01-01T00:00:60Z", "0000-01-01T00:00:00Z", "2001-1-1T0:0:0Z",
                    "2001-01-01T00:00:00Z\n"):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(bundle.BundleError, "created_at"):
                    bundle.pack(FAKE, SHA, KEY, bad)
                self.refused(forged(lambda m: m.update(created_at=bad)), "created_at")

    def test_reader_refuses_a_bundle_older_than_its_floor(self) -> None:
        blob = bundle.pack(FAKE, SHA, KEY, WHEN)
        for floor in (None, "2000-12-31T23:59:59Z", WHEN):
            with self.subTest(floor=floor):
                self.assertEqual(bundle.unpack(blob, KEY, not_before=floor).created_at, WHEN)
        with self.assertRaisesRegex(bundle.BundleError, "older than"):
            bundle.unpack(blob, KEY, not_before="2001-01-01T00:00:01Z")
        for floor in ("", "2001-01-01", "9999-99-99T99:99:99Z", 0):
            with self.subTest(floor=floor), \
                    self.assertRaisesRegex(bundle.BundleError, "not_before must be"):
                bundle.unpack(blob, KEY, not_before=floor)

    def test_only_the_two_known_members(self) -> None:
        for members in ({L_NAME: b""}, FAKE | {"observations/draws_X.csv": b""},
                        {"../escape": b"", P_NAME: b""}):
            with self.subTest(members=list(members)), \
                    self.assertRaisesRegex(bundle.BundleError, "members must be"):
                bundle.pack(members, SHA, KEY, WHEN)
        self.refused(forged(lambda m: m["members"][0].update(name="../escape")), "unknown")
        self.refused(forged(lambda m: m["members"].reverse()), "unknown")
        self.refused(forged(lambda m: m["members"].append(m["members"][0])), "member list")
        self.refused(forged(lambda m: m["members"].pop()), "member list")

    def test_strict_manifest(self) -> None:
        cases = {
            "manifest fields": lambda m: m.update(extra=1),
            "member list": lambda m: m["members"][0].update(path="x"),
            "created_at": lambda m: m.update(created_at="yesterday"),
            "code_sha": lambda m: m.update(code_sha="main"),
            "bad member size": lambda m: m["members"][0].update(size=True),
            "does not match": lambda m: m["members"][0].update(sha256="0" * 64),
        }
        for reason, change in cases.items():
            with self.subTest(reason=reason):
                self.refused(forged(change), reason)
        self.refused(forged(body=FAKE[L_NAME] + FAKE[P_NAME] + b"!"), "after the last")
        for text in (b"not json", b"[" * 4000, b'{"code_sha":1,"code_sha":2}'):
            with self.subTest(text=text[:20]), self.assertRaises(bundle.BundleError):
                bundle.unpack(seal(len(text).to_bytes(4, "big") + text), KEY)
        for plain in (b"", b"\0\0", (99).to_bytes(4, "big")):
            with self.subTest(plain=plain):
                self.refused(seal(plain), "manifest")


class Temp(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.data, self.remote = self.root / "data", self.root / "remote"
        self.store = blobstore.DirectoryStore(self.remote)

    def write(self, name: str, content: bytes) -> None:
        path = self.data / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def write_both(self, sources: tuple[str, ...] = ("abstract-test",)) -> None:
        self.write(L_NAME, made_up_csv("L", sources))
        self.write(P_NAME, made_up_csv("P", sources))


class StoreTest(Temp):
    def test_get_put_and_replace(self) -> None:
        self.assertIsNone(self.store.get())
        self.store.put(cleared(b"one"))
        self.store.put(cleared(b"two"))
        self.assertEqual(self.store.get(), b"two")
        self.assertEqual([p.name for p in self.remote.iterdir()], [blobstore.BUNDLE_NAME])

    def test_failed_write_keeps_the_old_bundle(self) -> None:
        self.store.put(cleared(b"old"))
        with mock.patch("os.replace", side_effect=OSError("disk")), self.assertRaises(OSError):
            self.store.put(cleared(b"new"))
        self.assertEqual(self.store.get(), b"old")
        self.assertEqual(len(list(self.remote.iterdir())), 1)  # no temporary file left

    def test_size_limit_both_ways(self) -> None:
        with mock.patch.object(blobstore, "MAX_BUNDLE", 4):
            with self.assertRaises(bundle.BundleError):
                self.store.put(cleared(b"12345"))
            self.assertFalse(self.remote.exists())
            self.remote.mkdir()
            self.store.path.write_bytes(b"12345")
            with self.assertRaises(bundle.BundleError):
                self.store.get()


class PublishTest(Temp):
    def denied(self, reason: str) -> None:
        store = mock.Mock()
        with self.assertRaisesRegex(publish.TransferDenied, reason):
            publish.publish(self.data, store, KEY_TEXT, SHA)
        store.put.assert_not_called()

    def test_allow_list_is_empty(self) -> None:
        self.assertEqual(publish.CLOUD_TRANSFER_ALLOWED, frozenset())

    def test_pack_then_put_cannot_skip_the_check(self) -> None:
        blob = bundle.pack(FAKE, SHA, KEY, WHEN)

        class Forged(publish.ClearedBundle):
            def __init__(self) -> None:
                self._blob = blob

        for item in (blob, bytearray(blob), Forged(), mock.Mock(), None):
            with self.subTest(item=type(item).__name__), \
                    self.assertRaisesRegex(publish.TransferDenied, "only what publish"):
                self.store.put(item)
        with self.assertRaisesRegex(publish.TransferDenied, "only publish"):
            publish.ClearedBundle(blob, object())
        self.assertFalse(self.remote.exists())

    def test_every_source_is_refused(self) -> None:
        ids = (*quality.SOURCES, "data.gov.tw:72921:index", "abstract-test", "")
        self.assertIn("tlc:72921-linked-zip", ids)
        for source in ids:
            with self.subTest(source=source):
                self.write_both((source,))
                self.denied("not confirmed")

    def test_one_refused_row_in_either_file_stops_everything(self) -> None:
        allowed = mock.patch.object(publish, "CLOUD_TRANSFER_ALLOWED",
                                    frozenset({"abstract-test"}))
        for bad in bundle.MEMBERS:
            with self.subTest(bad=bad), allowed:
                self.write_both()
                self.write(bad, made_up_csv(bad[-5], ("abstract-test", "abstract-other")))
                self.denied("abstract-other")

    def test_empty_missing_or_damaged_files_send_nothing(self) -> None:
        self.write_both()
        header = made_up_csv("L").split(b"\n")[0] + b"\n"
        self.write(L_NAME, header)
        self.denied("no rows")
        store = mock.Mock()
        self.write(L_NAME, made_up_csv("L").replace(b"2001-01-02", b"2001-01-03"))
        with self.assertRaises(draws.DataError):
            publish.publish(self.data, store, KEY_TEXT, SHA)
        (self.data / L_NAME).unlink()
        with self.assertRaises(OSError):
            publish.publish(self.data, store, KEY_TEXT, SHA)
        store.put.assert_not_called()

    def test_allowed_made_up_source_round_trips(self) -> None:
        # The list is patched only here: this is the path a future ruling would open.
        self.write_both()
        with mock.patch.object(publish, "CLOUD_TRANSFER_ALLOWED",
                               frozenset({"abstract-test"})):
            result = publish.publish(self.data, self.store, KEY_TEXT, SHA)
        blob = self.store.get()
        self.assertEqual(result, {"bytes": len(blob), "members": 2})
        opened = bundle.unpack(blob, KEY)
        self.assertEqual(opened.code_sha, SHA)
        self.assertEqual(opened.members,
                         {n: (self.data / n).read_bytes() for n in bundle.MEMBERS})

    def cli(self) -> tuple[int, str]:
        errors = io.StringIO()
        with mock.patch.dict(os.environ, {"LOTTO_BUNDLE_KEY": KEY_TEXT}), \
                contextlib.redirect_stderr(errors), contextlib.redirect_stdout(io.StringIO()):
            code = data_cli.main(["--data-dir", str(self.data), "publish",
                                  "--to", str(self.remote), "--code-ref", SHA])
        return code, errors.getvalue()

    def test_command_line_refuses_with_exit_2(self) -> None:
        self.write_both(("tlc:72921-linked-zip",))
        code, errors = self.cli()
        self.assertEqual(code, 2)
        self.assertIn("DENIED", errors)
        self.assertFalse(self.remote.exists())


if __name__ == "__main__":
    unittest.main()

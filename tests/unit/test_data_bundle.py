"""Encrypted bundle with keys from the documented generator and the real clock (D-089).

Members are data files with their header and no row (the empty state), the commit id is this
checkout's, every time is read from the system clock, and tampering changes bytes of a bundle
really produced here. Source records, rows and stand-ins are preserved, not run, under the
pending register; who may send which rows is not tested here.
"""
from __future__ import annotations

import base64
import hmac
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import fields
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.data import (blobstore, bundle, draws, publish, quality,  # noqa: E402
                               daily, provenance, runs)

# as deploy/nas/README.md makes a key; a new one each run, kept nowhere
KEY_TEXT = base64.b64encode(os.urandom(32)).decode()
KEY = bundle.parse_key(KEY_TEXT)
OTHER = bundle.parse_key(base64.b64encode(os.urandom(32)).decode())
PUBLIC = bundle.parse_verify_key(bundle.verify_key(KEY))
SHA = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True,
                     text=True).stdout.strip()
EMPTY_TABLE = (",".join(draws.CANONICAL) + "\n").encode()
MEMBERS = dict.fromkeys(bundle.MEMBERS, EMPTY_TABLE)


def made() -> tuple[str, bytes]:
    """(a minimum time read before packing, the bundle packed now)."""
    floor = bundle.now_utc()
    return floor, bundle.pack(MEMBERS, SHA, KEY)


def opened_by_a_browser(blob: bytes) -> bytes:
    """The plaintext under the real key, as remote.js hands it to the server."""
    start = len(bundle.HEADER) + bundle.NONCE_BYTES
    return AESGCM(KEY).decrypt(blob[len(bundle.HEADER):start], blob[start:],
                               blob[:len(bundle.HEADER)])


class BundleTest(unittest.TestCase):
    def refused(self, blob: bytes, floor: str, key: bytes = KEY) -> None:
        with self.assertRaises(bundle.BundleError):
            bundle.unpack(blob, key, floor)

    def test_round_trip(self) -> None:
        floor, blob = made()
        opened = bundle.unpack(blob, KEY, floor)
        self.assertEqual((opened.code_sha, opened.members), (SHA, MEMBERS))
        self.assertNotIn(EMPTY_TABLE, blob)
        self.assertNotEqual(blob, bundle.pack(MEMBERS, SHA, KEY, opened.created_at))  # nonce

    def test_any_changed_byte_is_refused(self) -> None:
        floor, blob = made()
        for index in range(len(blob)):
            with self.subTest(index=index):
                self.refused(blob[:index] + bytes([blob[index] ^ 1]) + blob[index + 1:], floor)

    def test_wrong_key_and_bad_keys(self) -> None:
        floor, blob = made()
        with self.assertRaisesRegex(bundle.BundleError, "authentication failed"):
            bundle.unpack(blob, OTHER, floor)
        with self.assertRaisesRegex(bundle.BundleError, "key must be"):
            bundle.unpack(blob, KEY[:-1], floor)
        self.assertEqual(bundle.parse_key(KEY_TEXT + "\n"), KEY)

    def test_every_truncation_and_extension_is_refused(self) -> None:
        floor, blob = made()
        for length in range(len(blob)):
            with self.subTest(length=length):
                self.refused(blob[:length], floor)
        self.refused(blob + blob[-1:], floor)

    def test_the_names_the_nas_in_service_writes(self) -> None:
        """T-288. The NAS runs 19951fd and is not upgraded with the app. With nothing to say
        it writes these names; change them here only together with a way to read its bundles."""
        _, blob = made()
        self.assertEqual(blob[:9], b"LSBUNDLE\x04")
        plain = opened_by_a_browser(blob)[bundle.SIGNATURE_BYTES:]
        manifest = json.loads(plain[4:4 + int.from_bytes(plain[:4], "big")])
        self.assertEqual(sorted(manifest), [
            "code_sha", "created_at", "daily_skipped", "members", "run", "sources",
            "sources_skipped"])
        self.assertEqual(sorted(manifest["run"]), [
            "attempt", "attempt_at", "changes", "download_at", "success_at"])
        self.assertEqual([sorted(entry) + [entry["name"]] for entry in manifest["members"]], [
            ["name", "sha256", "size", f"observations/draws_{game}.csv"] for game in "LP"])
        self.assertEqual(bundle.DAILY, ("daily/draws_L.csv", "daily/draws_P.csv"))
        self.assertEqual([f.name for f in fields(provenance.SourceFact)],
                         ["source_id", "url", "sha256", "time"])
        self.assertEqual(draws.CANONICAL, (
            "game", "period", "draw_date", "m1", "m2", "m3", "m4", "m5", "m6", "extra",
            "source_id", "retrieved_at", "content_sha256"))

    def test_reader_refuses_a_bundle_older_than_its_floor(self) -> None:
        _, blob = made()
        time.sleep(1.1)  # the clock itself moves past the second of the bundle
        with self.assertRaisesRegex(bundle.BundleError, "older than"):
            bundle.unpack(blob, KEY, bundle.now_utc())


class SignatureTest(unittest.TestCase):
    def refused(self, plain: bytes, floor: str, public: bytes = PUBLIC) -> None:
        with self.assertRaises(bundle.BadSignature):
            bundle.open_plain(plain, public, floor)

    def test_the_server_opens_what_the_nas_signed(self) -> None:
        floor, blob = made()
        self.assertEqual(bundle.open_plain(opened_by_a_browser(blob), PUBLIC, floor),
                         bundle.unpack(blob, KEY, floor))

    def test_the_signing_seed_is_derived_for_signing_alone(self) -> None:
        """A changed info string would silently change every deployment's public key."""
        prk = hmac.digest(bytes(32), KEY, "sha256")  # RFC 5869, no salt
        seed = hmac.digest(prk, b"lotto-studio bundle signature v1\x01", "sha256")
        self.assertEqual(bundle._signing_key(KEY).private_bytes_raw(), seed)
        self.assertNotEqual(seed, KEY)
        source = Path(bundle.__file__).read_text("utf-8")
        self.assertEqual((source.count("HKDF("), source.count("SIGNING_INFO")), (1, 2))
        blob = made()[1]
        for part in (seed, KEY):  # neither travels with the bundle
            self.assertNotIn(part, blob + opened_by_a_browser(blob))

    def test_any_changed_byte_truncation_or_extension(self) -> None:
        floor, blob = made()
        plain = opened_by_a_browser(blob)
        for index in range(len(plain)):
            self.refused(plain[:index] + bytes([plain[index] ^ 1]) + plain[index + 1:], floor)
            self.refused(plain[:index], floor)
        self.refused(plain + plain[-1:], floor)

    def test_another_key_no_signature_and_version_3(self) -> None:
        floor, blob = made()
        plain = opened_by_a_browser(blob)
        self.refused(plain, floor, bundle.parse_verify_key(bundle.verify_key(OTHER)))
        self.refused(plain[bundle.SIGNATURE_BYTES:], floor)

    def test_the_verify_key_is_not_taken_for_the_bundle_key(self) -> None:
        text = bundle.verify_key(KEY)
        self.assertRegex(text, r"^ed25519:[A-Za-z0-9+/]{43}=$")
        self.assertNotEqual(PUBLIC, KEY)
        for bad in (KEY_TEXT, text[:-4]):  # the real bundle key; the real verify key cut off
            with self.assertRaises(bundle.BadKey):
                bundle.parse_verify_key(bad)
        with self.assertRaises(bundle.BundleError):
            bundle.parse_key(text)


class ContentCheckTest(unittest.TestCase):
    """What the content checks say about the body of a bundle produced here, cut or altered;
    the signature in front of it is SignatureTest's matter."""

    def said(self, body: bytes, floor: str, daily: bool = True) -> str:
        with self.assertRaises(bundle.BundleError) as refused:
            bundle._parse(body, *bundle._window(floor, None), daily=daily)
        return str(refused.exception)

    def test_each_refusal_names_the_part_that_failed(self) -> None:
        floor, blob = made()
        body = opened_by_a_browser(blob)[bundle.SIGNATURE_BYTES:]
        first_member = 4 + int.from_bytes(body[:4], "big")
        for length in range(len(body)):
            with self.subTest(length=length):
                self.assertEqual(self.said(body[:length], floor),
                                 "bad manifest length" if length < first_member
                                 else "member does not match the manifest")
        self.assertEqual(self.said(body[:-1] + bytes([body[-1] ^ 1]), floor),
                         "member does not match the manifest")
        self.assertEqual(self.said(body + body[-1:], floor),
                         "unexpected data after the last member")
        self.assertEqual(self.said(body, floor, daily=False), "unexpected manifest fields")


class VersionThreeTest(unittest.TestCase):
    def test_a_version_4_bundle_cannot_pass_as_unsigned(self) -> None:
        floor, blob = made()
        altered = bundle.UNSIGNED_HEADER + blob[len(bundle.HEADER):]
        with self.assertRaises(bundle.AuthenticationFailed):
            bundle.unpack(altered, KEY, floor)


class TemplateTest(unittest.TestCase):
    """The base class holds the check, whatever the implementation does."""

    def test_every_implementation_refuses_raw_bytes(self) -> None:
        blob = made()[1]
        with tempfile.TemporaryDirectory() as tmp:
            store = blobstore.DirectoryStore(Path(tmp) / "store")
            for item in (blob, bytearray(blob), memoryview(blob), None):
                with self.subTest(item=type(item).__name__), \
                        self.assertRaises(publish.TransferDenied):
                    store.put(item)
            self.assertIsNone(store.get())

    def test_get_and_put_cannot_be_replaced(self) -> None:
        def put(self: object, blob: bytes) -> None:
            pass

        with self.assertRaisesRegex(TypeError, "_read and _write"):
            type("Skips", (blobstore.DirectoryStore,), {"put": put})
        with self.assertRaises(TypeError):
            blobstore.BlobStore()  # abstract


class PublishTest(unittest.TestCase):
    def test_allow_list_is_what_the_owner_permitted(self) -> None:  # D-068; no more
        self.assertEqual(publish.CLOUD_TRANSFER_ALLOWED, {
            "tlc:72921-linked-zip", "tlc:72921-linked-zip:owner_supplied"})
        self.assertEqual(publish.DAILY_TRANSFER_ALLOWED, {daily.SOURCE_ID})
        for source in publish.CLOUD_TRANSFER_ALLOWED | publish.DAILY_TRANSFER_ALLOWED:
            # sending is not publishing
            self.assertFalse(quality.SOURCES[source].redistribution_confirmed)

    def test_empty_missing_or_damaged_files_send_nothing(self) -> None:
        """Empty and missing only; damaged files are not made up here."""
        with tempfile.TemporaryDirectory() as tmp:
            data, store = Path(tmp) / "data", blobstore.DirectoryStore(Path(tmp) / "store")
            with self.assertRaises(OSError):
                publish.publish(data, store, KEY_TEXT, SHA)
            for name in bundle.MEMBERS:
                (data / name).parent.mkdir(parents=True, exist_ok=True)
                (data / name).write_bytes(EMPTY_TABLE)
            with self.assertRaisesRegex(publish.TransferDenied, "no rows"):
                publish.publish(data, store, KEY_TEXT, SHA)
            self.assertIsNone(store.get())


class DailyHaltedTest(unittest.TestCase):
    """The state comes from the machine itself (a log that cannot be opened), not from a
    written record."""

    def test_carried_only_while_halted(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            clear = runs.to_json(runs.read_run(data))
            self.assertNotIn("daily_halted", clear)  # an older app can still read this
            self.assertEqual(runs.from_json(clear).daily_halted, "")
            (data / daily.LOG_FILE).mkdir()
            halted = runs.read_run(data)
            self.assertEqual(halted.daily_halted, "unreadable")
            floor = bundle.now_utc()
            opened = bundle.unpack(bundle.pack(MEMBERS, SHA, KEY, run=halted), KEY, floor)
            self.assertEqual(opened.run.daily_halted, "unreadable")
        for word in ("", "fine", ["stopped"]):
            with self.assertRaises(ValueError):
                runs.from_json(clear | {"daily_halted": word})


if __name__ == "__main__":
    unittest.main()

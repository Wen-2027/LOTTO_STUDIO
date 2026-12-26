"""Encrypted bundle, directory store and the deny-by-default publish step (T-75).

No draw record is built (D-086): bundle members are opaque bytes, keys and commit ids are
fixed fakes. Where publish() reads the source id of each row, the reader is stood in for by
one that yields source ids and nothing else. Files exist only in temporary directories.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))

import data_cli  # noqa: E402
from lotto_studio.data import (blobstore, bundle, draws, provenance, publish,  # noqa: E402
                               quality, runs, store)

KEY = bytes(range(32))  # test key only
KEY_TEXT = base64.b64encode(KEY).decode()
SHA = "0123456789" * 4
WHEN = "2001-01-01T00:00:00Z"
FLOOR = "2000-01-01T00:00:00Z"
YEARLY = "tlc:72921-linked-zip"  # label only; every file fact below is made up
HEADER_ONLY = (",".join(draws.CANONICAL) + "\n").encode()  # a table without any row
FACT = provenance.SourceFact(YEARLY, "https://cdn.taiwanlottery.com.tw/abstract/a.zip",
                             "a" * 64, WHEN)
INDEX_FACT = provenance.SourceFact(provenance.INDEX_SOURCE,
                                   "https://data.gov.tw/abstract", "d" * 64, WHEN)
L_NAME, P_NAME = bundle.MEMBERS
DAILY_L, DAILY_P = bundle.DAILY
RESULT_PAGE = "ctbc:result-page"  # label only, as above
FAKE = {L_NAME: b"made-up L\n", P_NAME: b"made-up P\n"}


def ids_only(content: bytes) -> pd.DataFrame:
    """Stands in for the row reader: a line is a source id, and there is nothing else."""
    return pd.DataFrame({"source_id": content.decode().splitlines()}, dtype="string")


def ids_only_daily(content: bytes, game: str) -> tuple[pd.DataFrame | None, str]:
    return (None, "unreadable") if content == b"damaged" else (ids_only(content), "")


def cleared(blob: bytes) -> publish.ClearedBundle:
    """Reaches for the private seal: only to test how a store writes."""
    return publish.ClearedBundle(blob, publish._SEAL)


def signed(body: bytes, key: bytes = KEY) -> bytes:
    return bundle._signing_key(key).sign(bundle.HEADER + body) + body


def seal(body: bytes, header: bytes = bundle.HEADER) -> bytes:
    """A genuinely encrypted (and, but for version 3, signed) bundle around any body."""
    nonce, plain = bytes(12), signed(body) if header == bundle.HEADER else body
    return header + nonce + AESGCM(KEY).encrypt(nonce, plain, header)


def opened_by_a_browser(blob: bytes) -> bytes:
    """The plaintext as remote.js hands it to the server."""
    start = len(bundle.HEADER) + bundle.NONCE_BYTES
    return AESGCM(KEY).decrypt(blob[len(bundle.HEADER):start], blob[start:], blob[:9])


def forged(change=lambda manifest: None, body: bytes = FAKE[L_NAME] + FAKE[P_NAME]) -> bytes:
    manifest = {"created_at": WHEN, "code_sha": SHA, "members": [
        {"name": n, "size": len(FAKE[n]), "sha256": hashlib.sha256(FAKE[n]).hexdigest()}
        for n in bundle.MEMBERS], "sources": [], "sources_skipped": False,
        "run": runs.to_json(runs.RunState()), "daily_skipped": {}}
    change(manifest)
    text = json.dumps(manifest).encode()
    return seal(len(text).to_bytes(4, "big") + text + body)


class BundleTest(unittest.TestCase):
    def refused(self, blob: bytes, reason: str, key: bytes = KEY) -> None:
        with self.assertRaisesRegex(bundle.BundleError, reason):
            bundle.unpack(blob, key, FLOOR)

    def test_round_trip(self) -> None:
        blob = bundle.pack(FAKE, SHA, KEY, WHEN)
        self.assertEqual(bundle.unpack(blob, KEY, FLOOR), bundle.Bundle(WHEN, SHA, FAKE))
        self.assertNotIn(b"made-up", blob)
        self.assertNotEqual(blob, bundle.pack(FAKE, SHA, KEY, WHEN))  # fresh nonce
        self.assertEqual(bundle.unpack(forged(), KEY, FLOOR).members, FAKE)  # the helper is valid

    def test_any_changed_byte_is_refused(self) -> None:
        blob = bundle.pack(FAKE, SHA, KEY, WHEN)
        for index in range(len(blob)):
            changed = blob[:index] + bytes([blob[index] ^ 1]) + blob[index + 1:]
            with self.subTest(index=index), self.assertRaises(bundle.BundleError):
                bundle.unpack(changed, KEY, FLOOR)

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
                bundle.unpack(blob[:length], KEY, FLOOR)
        with self.assertRaises(bundle.BundleError):
            bundle.unpack(blob + b"\0", KEY, FLOOR)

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
        for floor in ("2000-12-31T23:59:59Z", WHEN):
            with self.subTest(floor=floor):
                self.assertEqual(bundle.unpack(blob, KEY, not_before=floor).created_at, WHEN)
        with self.assertRaisesRegex(bundle.BundleError, "older than"):
            bundle.unpack(blob, KEY, not_before="2001-01-01T00:00:01Z")
        for floor in (None, "", "2001-01-01", "9999-99-99T99:99:99Z", 0):
            with self.subTest(floor=floor), \
                    self.assertRaisesRegex(bundle.BundleError, "not_before must be"):
                bundle.unpack(blob, KEY, not_before=floor)

    def test_reader_refuses_a_bundle_dated_ahead_of_now(self) -> None:
        blob = bundle.pack(FAKE, SHA, KEY, WHEN)
        for now in (WHEN, "2000-12-31T23:55:00Z"):  # at most CLOCK_SKEW ahead
            with self.subTest(now=now):
                self.assertEqual(bundle.unpack(blob, KEY, FLOOR, now).created_at, WHEN)
        with self.assertRaisesRegex(bundle.FutureBundle, "ahead"):
            bundle.unpack(blob, KEY, FLOOR, "2000-12-31T23:54:59Z")
        with self.assertRaises(bundle.FutureBundle):  # against this machine's clock
            bundle.unpack(bundle.pack(FAKE, SHA, KEY, "9999-12-31T23:59:59Z"), KEY, FLOOR)
        with self.assertRaisesRegex(bundle.BundleError, "now must be"):
            bundle.unpack(blob, KEY, FLOOR, "")

    def test_source_records_round_trip(self) -> None:
        blob = bundle.pack(FAKE, SHA, KEY, WHEN, (FACT, INDEX_FACT), True)
        opened = bundle.unpack(blob, KEY, FLOOR)
        self.assertEqual((opened.sources, opened.sources_skipped), ((FACT, INDEX_FACT), True))
        self.assertNotIn(b"abstract/a.zip", blob)

    def test_bad_source_records_are_refused_both_ways(self) -> None:
        good = vars(FACT)
        bad = [good | change for change in (
            {"source_id": "abstract-test"}, {"source_id": 1},
            {"url": "http://cdn.taiwanlottery.com.tw/a.zip"},
            {"url": "https://example.invalid/a.zip"}, {"url": "https://data.gov.tw/a.zip"},
            {"url": good["url"] + " b"}, {"url": good["url"] + "\n"},
            {"url": good["url"] + "a" * 300}, {"url": None},
            {"sha256": "A" * 64}, {"sha256": "a" * 63}, {"time": "yesterday"}, {"time": 0})]
        for record in bad:
            with self.subTest(record=record):
                self.refused(forged(lambda m: m.update(sources=[record])), "source records")
                with self.assertRaisesRegex(bundle.BundleError, "source records"):
                    bundle.pack(FAKE, SHA, KEY, WHEN, (provenance.SourceFact(**record),))
        cases = [{"sources": {}}, {"sources": [[]]}, {"sources": [good | {"extra": 1}]},
                 {"sources": [{k: v for k, v in good.items() if k != "time"}]},
                 {"sources": [good] * (bundle.MAX_SOURCES + 1)}, {"sources_skipped": 1}]
        for change in cases:
            with self.subTest(change=str(change)[:60]):
                self.refused(forged(lambda m: m.update(change)), "source records")
        self.refused(forged(lambda m: m.pop("sources")), "manifest fields")
        with mock.patch.object(bundle, "MAX_MANIFEST", 300), \
                self.assertRaisesRegex(bundle.BundleError, "manifest too large"):
            bundle.pack(FAKE, SHA, KEY, WHEN, (FACT,))

    def test_only_the_two_known_members(self) -> None:
        for members in ({L_NAME: b""}, FAKE | {"observations/draws_X.csv": b""},
                        {"../escape": b"", P_NAME: b""}):
            with self.subTest(members=list(members)), \
                    self.assertRaisesRegex(bundle.BundleError, "members must be"):
                bundle.pack(members, SHA, KEY, WHEN)
        self.refused(forged(lambda m: m["members"][0].update(name="../escape")), "unknown")
        self.refused(forged(lambda m: m["members"].reverse()), "unknown")
        self.refused(forged(lambda m: m["members"].append(m["members"][0])), "unknown")
        self.refused(forged(lambda m: m["members"].pop()), "unknown")

    def test_daily_files_may_be_there_or_not(self) -> None:
        for extra in ({DAILY_L: b"one"}, {DAILY_P: b"two"}, {DAILY_P: b"two", DAILY_L: b"one"}):
            with self.subTest(extra=list(extra)):
                skipped = {n: "source" for n in bundle.DAILY if n not in extra}
                blob = bundle.pack(FAKE | extra, SHA, KEY, WHEN, daily_skipped=skipped)
                opened = bundle.unpack(blob, KEY, FLOOR)
                self.assertEqual((opened.members, opened.daily_skipped), (FAKE | extra, skipped))
        with self.assertRaisesRegex(bundle.BundleError, "too large"):
            bundle.pack(FAKE | {DAILY_L: bytes(store.MAX_DAILY + 1)}, SHA, KEY, WHEN)
        for bad in ({DAILY_L: "because"}, {L_NAME: "source"}, {DAILY_L: ["source"]}, ["x"], None):
            with self.subTest(bad=bad):
                self.refused(forged(lambda m: m.update(daily_skipped=bad)), "daily_skipped")
        with self.assertRaisesRegex(bundle.BundleError, "daily_skipped"):  # sent or left out
            bundle.pack(FAKE | {DAILY_L: b""}, SHA, KEY, WHEN, daily_skipped={DAILY_L: "size"})

        def daily_first(m: dict) -> None:
            m["members"].insert(0, {"name": DAILY_L, "size": 0,
                                    "sha256": hashlib.sha256(b"").hexdigest()})
        self.refused(forged(daily_first), "unknown")

    def test_strict_manifest(self) -> None:
        cases = {
            "manifest fields": lambda m: m.update(extra=1),
            "member list": lambda m: m["members"][0].update(path="x"),
            "run record": lambda m: m["run"].update(attempt="great"),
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
                bundle.unpack(seal(len(text).to_bytes(4, "big") + text), KEY, FLOOR)
        for plain in (b"", b"\0\0", (99).to_bytes(4, "big")):
            with self.subTest(plain=plain):
                self.refused(seal(plain), "manifest")


def ids(*sources: str) -> bytes:
    return "".join(f"{source}\n" for source in sources).encode()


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
        self.write(L_NAME, ids(*sources))
        self.write(P_NAME, ids(*sources))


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


class TemplateTest(unittest.TestCase):
    """The base class holds the check, whatever the implementation does."""

    class Memory(blobstore.BlobStore):
        def __init__(self) -> None:
            self.written: list[bytes] = []

        def _read(self, limit: int) -> bytes | None:
            return self.written[-1][:limit] if self.written else None

        def _write(self, blob: bytes) -> None:
            self.written.append(blob)

    def test_every_implementation_refuses_raw_bytes(self) -> None:
        store = self.Memory()
        for item in (b"raw", bytearray(b"raw"), memoryview(b"raw"), None):
            with self.subTest(item=type(item).__name__), \
                    self.assertRaises(publish.TransferDenied):
                store.put(item)
        self.assertEqual(store.written, [])
        store.put(cleared(b"ok"))
        self.assertEqual((store.written, store.get()), ([b"ok"], b"ok"))
        with mock.patch.object(blobstore, "MAX_BUNDLE", 1), \
                self.assertRaises(bundle.BundleError):
            store.get()

    def test_get_and_put_cannot_be_replaced(self) -> None:
        def put(self: object, blob: bytes) -> None:
            pass

        for bases, body in (((self.Memory,), {"put": put}),
                            ((blobstore.DirectoryStore,), {"put": put}),
                            ((self.Memory,), {"get": lambda self: None}),
                            ((type("Mixin", (), {"put": put}), blobstore.BlobStore), {})):
            with self.subTest(body=list(body), bases=bases), \
                    self.assertRaisesRegex(TypeError, "_read and _write"):
                type("Skips", bases, body)
        with self.assertRaises(TypeError):
            blobstore.BlobStore()  # abstract


class SignatureTest(unittest.TestCase):
    """open_plain(): what the app's server checks, never having the key (D-081)."""

    PUBLIC = bundle.parse_verify_key(bundle.verify_key(KEY))

    def refused(self, plain: bytes, error: type = bundle.BadSignature,
                public: bytes = PUBLIC) -> None:
        with self.assertRaises(error):
            bundle.open_plain(plain, public, FLOOR)

    def test_the_server_opens_what_the_nas_signed(self) -> None:
        blob = bundle.pack(FAKE, SHA, KEY, WHEN, (FACT, INDEX_FACT))
        plain = opened_by_a_browser(blob)
        self.assertEqual(bundle.open_plain(plain, self.PUBLIC, FLOOR),
                         bundle.unpack(blob, KEY, FLOOR))
        self.assertEqual(bundle.open_plain(plain, self.PUBLIC, WHEN, WHEN).members, FAKE)

    def test_the_signing_seed_is_derived_for_signing_alone(self) -> None:
        """A changed info string would silently change every deployment's public key."""
        prk = hmac.digest(bytes(32), KEY, "sha256")  # RFC 5869, no salt
        seed = hmac.digest(prk, b"lotto-studio bundle signature v1\x01", "sha256")
        self.assertEqual(bundle._signing_key(KEY).private_bytes_raw(), seed)
        self.assertNotEqual(seed, KEY)
        source = Path(bundle.__file__).read_text("utf-8")
        self.assertEqual((source.count("HKDF("), source.count("SIGNING_INFO")), (1, 2))
        blob = bundle.pack(FAKE, SHA, KEY, WHEN)
        for part in (seed, KEY):  # neither travels with the bundle
            self.assertNotIn(part, blob + opened_by_a_browser(blob))

    def test_any_changed_byte_truncation_or_extension(self) -> None:
        plain = opened_by_a_browser(bundle.pack(FAKE, SHA, KEY, WHEN))
        for index in range(len(plain)):
            self.refused(plain[:index] + bytes([plain[index] ^ 1]) + plain[index + 1:])
            self.refused(plain[:index])
        self.refused(plain + b"\0")

    def test_manifest_and_members_are_bound_together(self) -> None:
        """Each part comes from a properly signed bundle; only the mixture does not."""
        size = bundle.SIGNATURE_BYTES
        one = opened_by_a_browser(bundle.pack(FAKE, SHA, KEY, WHEN))
        two = opened_by_a_browser(bundle.pack({n: c[::-1] for n, c in FAKE.items()}, SHA, KEY,
                                              "2001-02-01T00:00:00Z"))
        tail = sum(map(len, FAKE.values()))
        self.assertEqual(len(one), len(two))
        self.refused(two[:-tail] + one[-tail:])  # members swapped
        self.refused(one[:size] + two[size:-tail] + one[-tail:])  # manifest swapped
        self.refused(two[:size] + one[size:])  # signature swapped
        text = one[size:]
        for old, new in ((WHEN, "2001-03-01T00:00:00Z"), (SHA, SHA[::-1]),
                         (hashlib.sha256(FAKE[L_NAME]).hexdigest(), "0" * 64),
                         ('"sources_skipped":false', '"sources_skipped":true '),
                         ('"attempt":""', '"attempt":"ok"')):
            with self.subTest(field=old):
                self.assertIn(old.encode(), text)
                self.refused(one[:size] + text.replace(old.encode(), new.encode(), 1))
        first, second = FAKE[L_NAME], FAKE[P_NAME]
        self.refused(one[:-tail] + second + first)  # members reordered

    def test_another_key_no_signature_and_version_3(self) -> None:
        blob = bundle.pack(FAKE, SHA, KEY, WHEN)
        plain = opened_by_a_browser(blob)
        body = plain[bundle.SIGNATURE_BYTES:]
        self.refused(plain, public=bundle.parse_verify_key(bundle.verify_key(bytes(32))))
        self.refused(body)
        self.refused(bytes(bundle.SIGNATURE_BYTES) + body)
        self.refused(signed(body, bytes(32)))
        self.refused(opened_by_a_browser(seal(body, bundle.UNSIGNED_HEADER)))
        self.refused(b"")
        # signed over the body alone, or as another version: the header counts too
        for header in (b"", bundle.UNSIGNED_HEADER):
            self.refused(bundle._signing_key(KEY).sign(header + body) + body)

    def test_size_and_time_limits_hold_for_a_signed_bundle(self) -> None:
        self.refused(bytes(bundle.MAX_PLAIN + 1), bundle.BundleError)
        plain = opened_by_a_browser(bundle.pack(FAKE, SHA, KEY, WHEN))
        for error, floor, now in ((bundle.StaleBundle, "2001-01-01T00:00:01Z", None),
                                  (bundle.FutureBundle, FLOOR, "2000-12-31T23:54:59Z")):
            with self.assertRaises(error):
                bundle.open_plain(plain, self.PUBLIC, floor, now)

    def test_the_verify_key_is_not_taken_for_the_bundle_key(self) -> None:
        text = bundle.verify_key(KEY)
        self.assertRegex(text, r"^ed25519:[A-Za-z0-9+/]{43}=$")
        self.assertNotEqual(self.PUBLIC, KEY)
        for bad in ("", KEY_TEXT, text[:-4], "ed25519:", f"ed25519: {KEY_TEXT}x"):
            with self.subTest(bad=bad), self.assertRaises(bundle.BadKey):
                bundle.parse_verify_key(bad)
        with self.assertRaises(bundle.BundleError):
            bundle.parse_key(text)


class VersionThreeTest(unittest.TestCase):
    """A file the NAS made before signatures stays restorable with the key."""

    # pack() of commit aa02f2c, with FAKE, SHA, KEY, WHEN, FACT and INDEX_FACT of this file
    MADE_BY_AA02F2C = base64.b64decode(
        "TFNCVU5ETEUDu688lUQq38ghTyw0xdMRvWjWdE4bq6ksgsd0RcQ416f5c/I6CN+xlsx6ow4rFacgeIcp"
        "kXqTWY+IMZ6v1Nzbp4Ezyrc3WmLVJ7DMfwse3tZk+HochGI8akO1Bqev4z3yYk7XAWufxaFFPj9m0Jkd"
        "CEzw72fAAKYxrD+6Pxwo0HZtYaffXZQh91Le1hTKX0ZJIcnMeCOwL4APRQm0OpaRRXxGehsn0tg+3/Hs"
        "8/uEIqi6JWmruC9IEcrZoCHEI5Pdc9s6WSbwivzungSA5K6+LkS6xvvRALhFOdG+cSzXU8qqFB54aDO5"
        "iOVET9rabQg1hAoEehKMAm1sga6F20rEn5p35/JGGDPe6s5hUyuU3BRpBU47OCaPrIP/qFgKRZ9ByRGm"
        "IqIsRasCKcfYmC6TBEs8CpJgnUi9AD1b0HLfd/RXsu0epdsaKsr4TUygEYDzFTFWy5YdjJQOuPTxsxwH"
        "TZpo8q9JvzlLKzIg4WKQycoY6fYwWqd3YmzHRhnP3VFWIJkKdFEpCGyqJ9mqtiG1GuZEvfin7g6YFUGu"
        "HEBQKdpJGMGGbyhbaQ9lSIM5GkbtEzmcX96U9B3K/UZ6dO4DsyHqdJjfzBUhQfzzyf0fs1iN39lI6ga/"
        "NjIf9FZnLSJVS793JO5AVVfQM1vtZXd2jAzfsNxhNNrr6b2EuMhpD9GR7Ms3O+c/d0ZnY7Ht99h/QS9i"
        "0NV9StMOrh1PZPg+O8zy5aq4xNbZHV7ZmGYFEpuaWa7ux3M3CmpSaNoT8ZDN5e34BALfFVHBVyum/24T"
        "TVf2vE9rVgScWoEH/09smQc5XUVAdUlwTnzq2sTVgKsM0WDIh7Sy3qwHde5AsXTpnm/kYXDP2UZe7vy+"
        "rZXIHdnsWM5JuUvF5Kcxc4A6N3VMnKjleVo8d5wvPMdf/bDZx7fyAudyT2LQGjvChY/6nGH95tmiNWsy"
        "xfMcp6zBLOyJ8SBbUQoLQeCY58oT9a19fJzHkQyzEhbRnZAAsCkYcHd6XOIREm0mWSbjdSuN2sYmvhVy"
        "53yorTzphKVxGCMrPKJ04nEuMTxcwZgpUJwK1LcFkpnJvGxnjD1c8ESO0jBWzZ5C+PNKefBlIZHfK3xD"
        "jCy0HAUhyQo0ZT7As9j76L6Rt5xgABluZD1OYwbN2rykvcHAWBtLhveGyxr9Z+04BqV1d7IIde+BT24y"
        "pLXpkMK1KEQqsRNIKODXmlu0G6UsfZV4QvlKNZt+WRy6NiSJUclJ2zHY1mFP05KGmJOm6xnB49I/M96k"
        "4hJSFdNcKibrrkg1")

    def test_restored_byte_for_byte(self) -> None:
        self.assertEqual(self.MADE_BY_AA02F2C[:9], b"LSBUNDLE\x03")
        self.assertEqual(bundle.unpack(self.MADE_BY_AA02F2C, KEY, FLOOR),
                         bundle.Bundle(WHEN, SHA, FAKE, (FACT, INDEX_FACT)))
        for index in (0, 8, 9, 40, len(self.MADE_BY_AA02F2C) - 1):
            changed = bytearray(self.MADE_BY_AA02F2C)
            changed[index] ^= 1
            with self.subTest(index=index), self.assertRaises(bundle.BundleError):
                bundle.unpack(bytes(changed), KEY, FLOOR)

    def test_a_version_4_bundle_cannot_pass_as_unsigned(self) -> None:
        blob = bundle.pack(FAKE, SHA, KEY, WHEN)
        self.assertEqual(blob[:9], b"LSBUNDLE\x04")
        with self.assertRaises(bundle.AuthenticationFailed):
            bundle.unpack(bundle.UNSIGNED_HEADER + blob[9:], KEY, FLOOR)

    def test_it_knows_no_daily_files(self) -> None:
        manifest = {"created_at": WHEN, "code_sha": SHA, "members": [
            {"name": n, "size": 0, "sha256": hashlib.sha256(b"").hexdigest()}
            for n in (*bundle.MEMBERS, DAILY_L)], "sources": [], "sources_skipped": False,
            "run": runs.to_json(runs.RunState())}
        for change, reason in (({}, "unknown"), ({"daily_skipped": {}}, "manifest fields")):
            text = json.dumps(manifest | change).encode()
            with self.subTest(reason=reason), self.assertRaisesRegex(bundle.BundleError, reason):
                bundle.unpack(seal(len(text).to_bytes(4, "big") + text, bundle.UNSIGNED_HEADER),
                              KEY, FLOOR)

    def test_the_app_refuses_it(self) -> None:
        with self.assertRaises(bundle.BadSignature):
            bundle.open_plain(opened_by_a_browser(self.MADE_BY_AA02F2C),
                              SignatureTest.PUBLIC, FLOOR)


class PublishTest(Temp):
    def stand_in(self, daily: bool = True) -> None:
        """From here on, files hold source ids only (see ids_only)."""
        readers = {"load_canonical": ids_only} | ({"check_rows": ids_only_daily} if daily else {})
        for name, reader in readers.items():
            patch = mock.patch.object(publish, name, reader)
            patch.start()
            self.addCleanup(patch.stop)

    def denied(self, reason: str) -> None:
        store = mock.Mock()
        with self.assertRaisesRegex(publish.TransferDenied, reason):
            publish.publish(self.data, store, KEY_TEXT, SHA)
        store.put.assert_not_called()

    def test_allow_list_is_what_the_owner_permitted(self) -> None:  # D-068; no more
        self.assertEqual(publish.CLOUD_TRANSFER_ALLOWED, {
            "tlc:72921-linked-zip", "tlc:72921-linked-zip:owner_supplied"})
        self.assertEqual(publish.DAILY_TRANSFER_ALLOWED, {RESULT_PAGE})
        for source in publish.CLOUD_TRANSFER_ALLOWED | publish.DAILY_TRANSFER_ALLOWED:
            # sending is not publishing
            self.assertFalse(quality.SOURCES[source].redistribution_confirmed)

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

    def test_every_other_source_is_refused(self) -> None:
        self.stand_in()
        for source in ("data.gov.tw:72921:index", "abstract-test", "", "tlc:72921",
                       "tlc:72921-linked-zip "):
            with self.subTest(source=source):
                self.write_both((source,))
                self.denied("not confirmed")

    def test_one_refused_row_in_either_file_stops_everything(self) -> None:
        allowed = mock.patch.object(publish, "CLOUD_TRANSFER_ALLOWED",
                                    frozenset({"abstract-test"}))
        self.stand_in()
        for bad in bundle.MEMBERS:
            with self.subTest(bad=bad), allowed:
                self.write_both()
                self.write(bad, ids("abstract-test", "abstract-other"))
                self.denied("abstract-other")

    def test_empty_missing_or_damaged_files_send_nothing(self) -> None:
        for name in bundle.MEMBERS:
            self.write(name, HEADER_ONLY)
        self.denied("no rows")
        store = mock.Mock()
        self.write(L_NAME, b"abstract")
        with self.assertRaises(draws.DataError):
            publish.publish(self.data, store, KEY_TEXT, SHA)
        (self.data / L_NAME).unlink()
        with self.assertRaises(OSError):
            publish.publish(self.data, store, KEY_TEXT, SHA)
        store.put.assert_not_called()

    def test_an_allowed_source_round_trips(self) -> None:
        # The list is patched only here: this is the path a future ruling would open.
        self.stand_in()
        self.write_both()
        with mock.patch.object(publish, "CLOUD_TRANSFER_ALLOWED",
                               frozenset({"abstract-test"})):
            result = publish.publish(self.data, self.store, KEY_TEXT, SHA)
        blob = self.store.get()
        self.assertEqual(result, {"bytes": len(blob), "members": 2,
                                  "verify_key": bundle.verify_key(KEY)})
        opened = bundle.unpack(blob, KEY, FLOOR)
        self.assertEqual((opened.sources, opened.sources_skipped), ((), False))
        self.assertEqual(opened.code_sha, SHA)
        self.assertEqual(opened.members,
                         {n: (self.data / n).read_bytes() for n in bundle.MEMBERS})

    def test_each_file_has_its_own_sources(self) -> None:
        self.stand_in()
        self.write_both((RESULT_PAGE,))  # not in the yearly files
        self.denied("not confirmed")
        self.write_both((YEARLY,))
        self.write(DAILY_L, ids(YEARLY))  # nor the other way round
        self.write(DAILY_P, ids(RESULT_PAGE, "abstract-test"))
        result = publish.publish(self.data, self.store, KEY_TEXT, SHA)
        self.assertEqual((result["members"], result["daily_skipped"]),
                         (2, {DAILY_L: "source", DAILY_P: "source"}))
        self.assertEqual(bundle.unpack(self.store.get(), KEY, FLOOR).daily_skipped,
                         result["daily_skipped"])

    def test_a_bad_daily_file_is_left_out_with_its_reason(self) -> None:
        self.stand_in(daily=False)  # the daily files are read by the real reader
        self.write_both((YEARLY,))
        for content, why in ((b"abstract", "unreadable"), (b"", "unreadable"),
                             (bytes(store.MAX_DAILY + 1), "size")):
            with self.subTest(why=why, start=content[:20]):
                self.write(DAILY_L, content)
                publish.publish(self.data, self.store, KEY_TEXT, SHA)
                opened = bundle.unpack(self.store.get(), KEY, FLOOR)
                self.assertEqual((set(opened.members), opened.daily_skipped),
                                 (set(bundle.MEMBERS), {DAILY_L: why}))
        self.write(DAILY_L, HEADER_ONLY)  # no rows: nothing to say
        self.assertNotIn("daily_skipped", publish.publish(self.data, self.store, KEY_TEXT, SHA))

    def test_a_new_daily_row_is_sent_and_nothing_else_of_that_source(self) -> None:
        self.stand_in()
        self.write_both((YEARLY,))
        state = self.data / "state.json"

        def send() -> dict[str, object]:
            return publish.publish(self.data, self.store, KEY_TEXT, SHA, state)

        self.assertEqual(send()["members"], 2)
        self.assertEqual(send()["unchanged"], 1)
        self.write("manifest.jsonl", json.dumps({
            "source_id": RESULT_PAGE, "origin": "https://lotto.ctbcbank.com/result_all.htm",
            "sha256": "c" * 64, "retrieved_at": WHEN}).encode())
        self.write("daily_log.jsonl", b'{"status": "stopped", "detail": "private reason"}\n')
        self.write("daily_stop.json", b'{"reason": "private reason"}')
        self.assertEqual(send()["unchanged"], 1)  # none of these is sent
        self.write(DAILY_L, ids(RESULT_PAGE))
        self.assertEqual(send()["members"], 3)
        self.assertEqual(send()["unchanged"], 1)
        plain = opened_by_a_browser(self.store.get())
        for text in (b"private reason", b"result_all", b"c" * 64, b"stopped"):
            self.assertNotIn(text, plain)
        (self.data / DAILY_L).write_bytes(b"damaged")
        self.assertEqual(send()["members"], 2)  # the app hears of that too
        (self.data / DAILY_L).unlink()
        self.assertEqual(send()["members"], 2)  # and that the reason is gone: same rows
        self.assertEqual(send()["unchanged"], 1)

    def test_a_source_switched_off_or_not_allowed_is_not_sent(self) -> None:
        self.stand_in()
        self.write_both((YEARLY,))
        self.write(DAILY_L, ids(RESULT_PAGE))
        off = {RESULT_PAGE: quality.Source(True, True)}
        for patch, skipped in (
                (mock.patch.dict(quality.SOURCES, off), {}),
                (mock.patch.object(publish, "DAILY_TRANSFER_ALLOWED", frozenset()),
                 {DAILY_L: "source"})):
            with self.subTest(skipped=skipped), patch:
                publish.publish(self.data, self.store, KEY_TEXT, SHA)
            opened = bundle.unpack(self.store.get(), KEY, FLOOR)
            self.assertEqual((set(opened.members), opened.daily_skipped),
                             (set(bundle.MEMBERS), skipped))

    def test_the_mark_of_the_version_before_sends_again(self) -> None:
        self.stand_in()
        self.write_both((YEARLY,))
        state = self.data / "state.json"
        self.write("state.json", b'{"ok": true, "sent": "' + b"0" * 64 + b'"}')
        self.assertEqual(publish.publish(self.data, self.store, KEY_TEXT, SHA, state)["members"], 2)

    def test_source_facts_of_the_manifest_go_along(self) -> None:
        self.stand_in()
        self.write_both((FACT.source_id,))
        record = {"source_id": FACT.source_id, "origin": FACT.url, "sha256": FACT.sha256,
                  "retrieved_at": FACT.time}
        link = {"source_id": INDEX_FACT.source_id, "origin": INDEX_FACT.url,
                "sha256": INDEX_FACT.sha256, "retrieved_at": INDEX_FACT.time}
        unsent = next(i for i in quality.SOURCES
                      if provenance.is_yearly(i) and i != FACT.source_id)
        other = record | {"source_id": unsent, "sha256": "e" * 64}
        self.write("manifest.jsonl", "\n".join(
            [*map(json.dumps, (record, link, other)), "not json"]).encode())
        with mock.patch.object(publish, "CLOUD_TRANSFER_ALLOWED",
                               frozenset({FACT.source_id})):
            publish.publish(self.data, self.store, KEY_TEXT, SHA)
        opened = bundle.unpack(self.store.get(), KEY, FLOOR)
        self.assertEqual((opened.sources, opened.sources_skipped), ((FACT, INDEX_FACT), True))

    def cli(self) -> tuple[int, str]:
        errors = io.StringIO()
        with mock.patch.dict(os.environ, {"LOTTO_BUNDLE_KEY": KEY_TEXT}), \
                contextlib.redirect_stderr(errors), contextlib.redirect_stdout(io.StringIO()):
            code = data_cli.main(["--data-dir", str(self.data), "publish",
                                  "--to", str(self.remote), "--code-ref", SHA])
        return code, errors.getvalue()

    def test_command_line_refuses_with_exit_2(self) -> None:
        self.stand_in()
        self.write_both()  # a source nobody permitted
        code, errors = self.cli()
        self.assertEqual(code, 2)
        self.assertIn("DENIED", errors)
        self.assertFalse(self.remote.exists())


if __name__ == "__main__":
    unittest.main()

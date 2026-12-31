"""Encrypted bundle of the draw files for remote storage (T-75).

Layout: MAGIC, version byte, 12-byte nonce, AES-256-GCM ciphertext with tag; the
magic and version are authenticated too. Plaintext (version 4): an Ed25519 signature
over header and body, then the body: 4-byte big-endian manifest length, JSON manifest,
the member bytes in manifest order (no compression). Parsing is strict: size limits,
a fixed member list, per-member SHA-256. The manifest also carries the source facts of
provenance.py and the outcome of the last update from runs.py. The two observation files
are always there; the rows of the daily result page (daily.py) are left out when there
are none, or with a reason in ``daily_skipped`` when publish.py turned the file down.

The signature is for the app (D-081): there the browser decrypts, and the server, which
never has the key, must not take the browser's word. The signing key is derived from the
bundle key, so the NAS keeps no further secret; its public half is a setting of the app.
open_plain() is that server's way in. Version 3, unsigned, is still read by unpack()
alone, for files made before: it has the two observation files and no ``daily_skipped``.
pack() writes version 4 only.

Packing grants no right to send anything: publish.py decides that. unpack() needs
``not_before``, the newest ``created_at`` the reader has accepted (reader.py keeps
it), and refuses a bundle dated ahead of the current time.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timedelta

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import runs
from .provenance import SourceFact, is_valid
from .store import MAX_DAILY, now_utc

HEADER = b"LSBUNDLE\x04"  # magic + format version
UNSIGNED_HEADER = b"LSBUNDLE\x03"  # the version before signatures
SIGNING_INFO = b"lotto-studio bundle signature v1"
VERIFY_PREFIX = "ed25519:"
MEMBERS = ("observations/draws_L.csv", "observations/draws_P.csv")
DAILY = ("daily/draws_L.csv", "daily/draws_P.csv")  # may be absent
SKIPPED = frozenset({"source", "unreadable", "size"})  # why a daily file was left out
MAX_MEMBER = 4 * 1024 * 1024
LIMITS = dict.fromkeys(MEMBERS, MAX_MEMBER) | dict.fromkeys(DAILY, MAX_DAILY)  # in order
MAX_MANIFEST = 1024 * 1024
MAX_SOURCES = 2000
CLOCK_SKEW = timedelta(minutes=5)  # how far created_at may lie ahead of the reader
KEY_BYTES, NONCE_BYTES, TAG_BYTES, SIGNATURE_BYTES = 32, 12, 16, 64
MAX_PLAIN = SIGNATURE_BYTES + 4 + MAX_MANIFEST + sum(LIMITS.values())
MAX_BUNDLE = len(HEADER) + NONCE_BYTES + MAX_PLAIN + TAG_BYTES


class BundleError(ValueError):
    """Refused. The message never contains key or member bytes."""


class BadKey(BundleError):
    pass


class AuthenticationFailed(BundleError):
    pass


class BadSignature(BundleError):
    pass


class StaleBundle(BundleError):
    pass


class FutureBundle(BundleError):
    pass


@dataclass(frozen=True)
class Bundle:
    created_at: str  # UTC, YYYY-MM-DDTHH:MM:SSZ
    code_sha: str  # commit that packed it
    members: dict[str, bytes]
    sources: tuple[SourceFact, ...] = ()
    sources_skipped: bool = False  # some manifest records could not be used
    run: runs.RunState = field(default_factory=runs.RunState)
    daily_skipped: dict[str, str] = field(default_factory=dict)  # DAILY name -> SKIPPED


def parse_key(text: str) -> bytes:
    """A key is 32 random bytes written in base64."""
    try:
        key = base64.b64decode(text.strip(), validate=True)
    except ValueError:
        raise BadKey("key is not valid base64") from None
    _check_key(key)
    return key


def _check_key(key: bytes) -> None:
    if not isinstance(key, bytes) or len(key) != KEY_BYTES:
        raise BadKey(f"key must be {KEY_BYTES} bytes")


def _signing_key(key: bytes) -> Ed25519PrivateKey:
    _check_key(key)
    return Ed25519PrivateKey.from_private_bytes(
        HKDF(SHA256(), KEY_BYTES, salt=None, info=SIGNING_INFO).derive(key))


def verify_key(key: bytes) -> str:
    """The public key that checks what pack() signs with this bundle key. Not a secret.
    Its prefix tells it from the bundle key, which is 32 bytes in base64 as well."""
    public = _signing_key(key).public_key().public_bytes_raw()
    return VERIFY_PREFIX + base64.b64encode(public).decode("ascii")


def parse_verify_key(text: str) -> bytes:
    if not text.startswith(VERIFY_PREFIX):
        raise BadKey("not a verify key")
    return parse_key(text.removeprefix(VERIFY_PREFIX))


def parse_time(value: object, field: str) -> datetime:
    """An existing UTC time written exactly as YYYY-MM-DDTHH:MM:SSZ."""
    # the pattern fixes the width, which strptime alone does not; strptime checks ranges
    if isinstance(value, str) and re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        try:
            return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            pass
    raise BundleError(f"{field} must be a UTC time")


def _check_stamp(created_at: object, code_sha: object) -> datetime:
    created = parse_time(created_at, "created_at")
    if not (isinstance(code_sha, str) and re.fullmatch(r"[0-9a-f]{40}", code_sha)):
        raise BundleError("code_sha must be a full commit SHA")
    return created


def _check_sources(sources: Sequence[SourceFact], skipped: object) -> None:
    if len(sources) > MAX_SOURCES or type(skipped) is not bool or not all(map(is_valid, sources)):
        raise BundleError("bad source records")


def _check_skipped(skipped: object, members: Collection[str]) -> dict[str, str]:
    if not (isinstance(skipped, Mapping) and all(
            name in DAILY and name not in members and isinstance(why, str) and why in SKIPPED
            for name, why in skipped.items())):
        raise BundleError("bad daily_skipped record")
    return dict(skipped)


def pack(members: Mapping[str, bytes], code_sha: str, key: bytes,
         created_at: str | None = None, sources: Sequence[SourceFact] = (),
         sources_skipped: bool = False, run: runs.RunState | None = None,
         daily_skipped: Mapping[str, str] | None = None) -> bytes:
    _check_key(key)
    created_at = created_at or now_utc()
    _check_stamp(created_at, code_sha)
    if not set(MEMBERS) <= set(members) <= set(LIMITS):
        raise BundleError(f"members must be {list(MEMBERS)}, with or without {list(DAILY)}")
    names = [name for name in LIMITS if name in members]
    if any(len(members[name]) > LIMITS[name] for name in names):
        raise BundleError("member too large")
    _check_sources(sources, sources_skipped)
    manifest = json.dumps({
        "created_at": created_at, "code_sha": code_sha,
        "members": [{"name": n, "size": len(members[n]),
                     "sha256": hashlib.sha256(members[n]).hexdigest()} for n in names],
        "sources": [asdict(s) for s in sources], "sources_skipped": sources_skipped,
        "run": runs.to_json(run or runs.RunState()),
        "daily_skipped": _check_skipped(daily_skipped or {}, names),
    }, separators=(",", ":")).encode()
    if len(manifest) > MAX_MANIFEST:
        raise BundleError("manifest too large")
    body = b"".join((len(manifest).to_bytes(4, "big"), manifest,
                     *(members[n] for n in names)))
    plain = _signing_key(key).sign(HEADER + body) + body
    nonce = os.urandom(NONCE_BYTES)
    return HEADER + nonce + AESGCM(key).encrypt(nonce, plain, HEADER)


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    if len({k for k, _ in pairs}) != len(pairs):
        raise BundleError("manifest repeats a field")
    return dict(pairs)


def unpack(blob: bytes, key: bytes, not_before: str, now: str | None = None) -> Bundle:
    """Everything or BundleError; nothing is read before the tag is verified.

    A bundle older than ``not_before`` or dated more than CLOCK_SKEW after ``now``
    (default: this machine's clock) is refused. Both use the format of created_at.
    """
    public = parse_verify_key(verify_key(key))
    window = _window(not_before, now)
    if len(blob) > MAX_BUNDLE:
        raise BundleError("bundle too large")
    start = len(HEADER) + NONCE_BYTES
    if len(blob) < start + TAG_BYTES:
        raise BundleError("bundle truncated")
    header = blob[:len(HEADER)]
    if header not in (HEADER, UNSIGNED_HEADER):
        raise BundleError("not a bundle of a supported version")
    try:
        plain = AESGCM(key).decrypt(blob[len(HEADER):start], blob[start:], header)
    except InvalidTag:
        raise AuthenticationFailed("authentication failed: wrong key or altered bundle") from None
    if header == UNSIGNED_HEADER:
        return _parse(plain, *window, daily=False)
    return _parse(_signed(plain, public), *window)


def open_plain(plain: bytes, public: bytes, not_before: str, now: str | None = None) -> Bundle:
    """The same for a version 4 bundle somebody else decrypted: the signature is checked
    first, and nothing that person says about it counts."""
    window = _window(not_before, now)
    return _parse(_signed(plain, public), *window)


def deploy_file(blob: bytes, key: bytes) -> bytes:
    """The one data file of the private deployment (D-097): the line with the public key,
    then the signed plaintext of a signed bundle. Nothing in it is a secret, and the
    signing key cannot be derived from it."""
    if not blob.startswith(HEADER):
        raise BundleError("not a signed bundle")
    start = len(HEADER) + NONCE_BYTES
    try:
        plain = AESGCM(key).decrypt(blob[len(HEADER):start], blob[start:], HEADER)
    except InvalidTag:
        raise AuthenticationFailed("authentication failed: wrong key or altered bundle") from None
    return verify_key(key).encode("ascii") + b"\n" + plain


def open_deploy(data: bytes, not_before: str, now: str | None = None) -> Bundle:
    """What deploy_file() made: the signature and every content check, as for any bundle."""
    line, _, plain = data.partition(b"\n")
    return open_plain(plain, parse_verify_key(line.decode("ascii", "replace")), not_before, now)


def _window(not_before: str, now: str | None) -> tuple[datetime, datetime]:
    return (parse_time(not_before, "not_before"),
            parse_time(now_utc() if now is None else now, "now") + CLOCK_SKEW)


def _signed(plain: bytes, public: bytes) -> bytes:
    """The body, once its signature holds."""
    if len(plain) > MAX_PLAIN:
        raise BundleError("bundle too large")
    signature, body = plain[:SIGNATURE_BYTES], plain[SIGNATURE_BYTES:]
    _check_key(public)
    try:
        Ed25519PublicKey.from_public_bytes(public).verify(signature, HEADER + body)
    except (InvalidSignature, ValueError):
        raise BadSignature("the signature does not match") from None
    return body


def _manifest(plain: bytes, daily: bool) -> tuple[dict, int]:
    """(the manifest, where the first member starts)."""
    size = int.from_bytes(plain[:4], "big")
    offset = 4 + size
    if len(plain) < 4 or size > MAX_MANIFEST or offset > len(plain):
        raise BundleError("bad manifest length")
    try:
        manifest = json.loads(plain[4:offset].decode("utf-8"), object_pairs_hook=_unique)
    except BundleError:
        raise
    except (ValueError, RecursionError):
        raise BundleError("manifest is not valid JSON") from None
    if not isinstance(manifest, dict) or set(manifest) != {
            "created_at", "code_sha", "members", "sources", "sources_skipped", "run",
            *(["daily_skipped"] if daily else [])}:
        raise BundleError("unexpected manifest fields")
    return manifest, offset


def _sources(records: object, skipped: object) -> tuple[SourceFact, ...]:
    names = {f.name for f in fields(SourceFact)}
    if not (isinstance(records, list)
            and all(isinstance(r, dict) and set(r) == names for r in records)):
        raise BundleError("bad source records")
    sources = tuple(SourceFact(**r) for r in records)
    _check_sources(sources, skipped)
    return sources


def _run(record: object) -> runs.RunState:
    try:
        return runs.from_json(record)
    except ValueError:
        raise BundleError("bad run record") from None


def _listed(entries: object, daily: bool) -> list[str]:
    """The names of the member list, once its shape, names and order hold."""
    if not (isinstance(entries, list) and all(
            isinstance(e, dict) and set(e) == {"name", "size", "sha256"} for e in entries)):
        raise BundleError("unexpected member list")
    listed, known = [e["name"] for e in entries], LIMITS if daily else MEMBERS
    # every required name, and nothing twice, unknown or out of order
    if listed != [n for n in known if n in MEMBERS or n in listed]:
        raise BundleError("unknown, missing or reordered member")
    return listed


def _members(entries: object, plain: bytes, offset: int, daily: bool) -> dict[str, bytes]:
    """The files the manifest lists, which must be all of ``plain`` from ``offset`` on."""
    listed = _listed(entries, daily)
    members: dict[str, bytes] = {}
    for name, entry in zip(listed, entries):
        length = entry["size"]
        if type(length) is not int or not 0 <= length <= LIMITS[name]:
            raise BundleError("bad member size")
        content = plain[offset:offset + length]
        if len(content) != length or hashlib.sha256(content).hexdigest() != entry["sha256"]:
            raise BundleError("member does not match the manifest")
        members[name] = content
        offset += length
    if offset != len(plain):
        raise BundleError("unexpected data after the last member")
    return members


def _parse(plain: bytes, floor: datetime, latest: datetime, daily: bool = True) -> Bundle:
    manifest, offset = _manifest(plain, daily)
    created = _check_stamp(manifest["created_at"], manifest["code_sha"])
    if created > latest:
        raise FutureBundle("bundle is dated ahead of the current time")
    if created < floor:
        raise StaleBundle("bundle is older than not_before")
    sources = _sources(manifest["sources"], manifest["sources_skipped"])
    run = _run(manifest["run"])
    members = _members(manifest["members"], plain, offset, daily)
    return Bundle(manifest["created_at"], manifest["code_sha"], members, sources,
                  manifest["sources_skipped"], run,
                  _check_skipped(manifest["daily_skipped"], members) if daily else {})

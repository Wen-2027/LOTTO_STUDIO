"""Encrypted bundle of the two observation files for remote storage (T-75).

Layout: MAGIC, version byte, 12-byte nonce, AES-256-GCM ciphertext with tag; the
magic and version are authenticated too. Plaintext: 4-byte big-endian manifest
length, JSON manifest, then the member bytes in manifest order (no compression).
Parsing is strict: size limits, a fixed member list, per-member SHA-256.

Packing grants no right to send anything: publish.py decides that. An older,
genuine bundle still opens unless the reader passes ``not_before`` to unpack():
the newest ``created_at`` it has accepted, kept somewhere that persists.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .store import now_utc

HEADER = b"LSBUNDLE\x01"  # magic + format version 1
MEMBERS = ("observations/draws_L.csv", "observations/draws_P.csv")
MAX_MEMBER = 4 * 1024 * 1024
MAX_MANIFEST = 4096
KEY_BYTES, NONCE_BYTES, TAG_BYTES = 32, 12, 16
MAX_BUNDLE = (len(HEADER) + NONCE_BYTES + 4 + MAX_MANIFEST + len(MEMBERS) * MAX_MEMBER
              + TAG_BYTES)


class BundleError(ValueError):
    """Refused. The message never contains key or member bytes."""


@dataclass(frozen=True)
class Bundle:
    created_at: str  # UTC, YYYY-MM-DDTHH:MM:SSZ
    code_sha: str  # commit that packed it
    members: dict[str, bytes]


def parse_key(text: str) -> bytes:
    """A key is 32 random bytes written in base64."""
    try:
        key = base64.b64decode(text.strip(), validate=True)
    except ValueError:
        raise BundleError("key is not valid base64") from None
    _check_key(key)
    return key


def _check_key(key: bytes) -> None:
    if not isinstance(key, bytes) or len(key) != KEY_BYTES:
        raise BundleError(f"key must be {KEY_BYTES} bytes")


def _utc_time(value: object, field: str) -> datetime:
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
    created = _utc_time(created_at, "created_at")
    if not (isinstance(code_sha, str) and re.fullmatch(r"[0-9a-f]{40}", code_sha)):
        raise BundleError("code_sha must be a full commit SHA")
    return created


def pack(members: Mapping[str, bytes], code_sha: str, key: bytes,
         created_at: str | None = None) -> bytes:
    _check_key(key)
    created_at = created_at or now_utc()
    _check_stamp(created_at, code_sha)
    if set(members) != set(MEMBERS):
        raise BundleError(f"members must be exactly {list(MEMBERS)}")
    if any(len(members[name]) > MAX_MEMBER for name in MEMBERS):
        raise BundleError("member too large")
    manifest = json.dumps({
        "created_at": created_at, "code_sha": code_sha,
        "members": [{"name": n, "size": len(members[n]),
                     "sha256": hashlib.sha256(members[n]).hexdigest()} for n in MEMBERS],
    }, separators=(",", ":")).encode()
    plain = b"".join((len(manifest).to_bytes(4, "big"), manifest,
                      *(members[n] for n in MEMBERS)))
    nonce = os.urandom(NONCE_BYTES)
    return HEADER + nonce + AESGCM(key).encrypt(nonce, plain, HEADER)


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    if len({k for k, _ in pairs}) != len(pairs):
        raise BundleError("manifest repeats a field")
    return dict(pairs)


def unpack(blob: bytes, key: bytes, not_before: str | None = None) -> Bundle:
    """Everything or BundleError; nothing is read before the tag is verified.

    With ``not_before`` (same format as created_at) an older bundle is refused.
    """
    _check_key(key)
    floor = None if not_before is None else _utc_time(not_before, "not_before")
    if len(blob) > MAX_BUNDLE:
        raise BundleError("bundle too large")
    start = len(HEADER) + NONCE_BYTES
    if len(blob) < start + TAG_BYTES:
        raise BundleError("bundle truncated")
    if blob[:len(HEADER)] != HEADER:
        raise BundleError("not a bundle of a supported version")
    try:
        plain = AESGCM(key).decrypt(blob[len(HEADER):start], blob[start:], HEADER)
    except InvalidTag:
        raise BundleError("authentication failed: wrong key or altered bundle") from None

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
    if not isinstance(manifest, dict) or set(manifest) != {"created_at", "code_sha", "members"}:
        raise BundleError("unexpected manifest fields")
    created = _check_stamp(manifest["created_at"], manifest["code_sha"])
    if floor is not None and created < floor:
        raise BundleError("bundle is older than not_before")
    entries = manifest["members"]
    if not (isinstance(entries, list) and len(entries) == len(MEMBERS) and all(
            isinstance(e, dict) and set(e) == {"name", "size", "sha256"} for e in entries)):
        raise BundleError("unexpected member list")

    members: dict[str, bytes] = {}
    for name, entry in zip(MEMBERS, entries):
        if entry["name"] != name:
            raise BundleError("unknown, missing or reordered member")
        length = entry["size"]
        if type(length) is not int or not 0 <= length <= MAX_MEMBER:
            raise BundleError("bad member size")
        content = plain[offset:offset + length]
        if len(content) != length or hashlib.sha256(content).hexdigest() != entry["sha256"]:
            raise BundleError("member does not match the manifest")
        members[name] = content
        offset += length
    if offset != len(plain):
        raise BundleError("unexpected data after the last member")
    return Bundle(manifest["created_at"], manifest["code_sha"], members)

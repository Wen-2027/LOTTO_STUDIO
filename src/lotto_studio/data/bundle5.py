"""Version 5 bundles, signed by a private key of its own that stays on the NAS (T-130).

NOT enabled: nothing in the product imports this module, publish() still writes version 4
and the app still accepts version 4 only (remote.py, remote.js). Wiring it in changes who
can forge data and needs D2 (deploy/cloud/README.md, T-128).

Layout: HEADER, nonce, AES-256-GCM under the bundle key of signature + body, the header
authenticated. The body is that of version 4; the Ed25519 signature covers HEADER + body.
The bundle key only encrypts: holding it no longer makes a bundle the reader accepts.

The reader trusts the public keys in PINNED alone, at most two for a change of key; while
it is empty everything is refused. No setting and no data file can add one. Versions 3 and
4 are refused too, so the holder of the bundle key cannot forge by falling back. An old
version 5 bundle is kept out by ``not_before``: the fixed minimum time and what this
process has already accepted (reader.MemoryFloor).
"""
from __future__ import annotations

import base64
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import bundle

HEADER = b"LSBUNDLE\x05"
PINNED: tuple[str, ...] = ()  # "ed25519:..." public keys of the NAS; changed by audited code only
MAX_PINNED = 2
MAX_KEY_FILE = 100  # bytes: 32 in base64 and a newline


def public_text(signer: Ed25519PrivateKey) -> str:
    """The public half, written as bundle.verify_key() writes one. Not a secret."""
    public = signer.public_key().public_bytes_raw()
    return bundle.VERIFY_PREFIX + base64.b64encode(public).decode("ascii")


def create_sign_key(path: Path) -> str:
    """A new private key, from the system's randomness, in a new file only its owner may
    read; it is never overwritten. Returns the public half."""
    signer = Ed25519PrivateKey.generate()
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "wb") as stream:
        stream.write(base64.b64encode(signer.private_bytes_raw()) + b"\n")
    return public_text(signer)


def load_sign_key(path: Path) -> Ed25519PrivateKey:
    if os.name == "posix" and path.stat().st_mode & 0o077:
        raise bundle.BadKey("the signing key file is open to others")
    with path.open("rb") as stream:
        text = stream.read(MAX_KEY_FILE + 1)
    if len(text) > MAX_KEY_FILE:
        raise bundle.BadKey("not a signing key file")
    return Ed25519PrivateKey.from_private_bytes(bundle.parse_key(text.decode("ascii", "replace")))


def pack(signer: Ed25519PrivateKey, members: Mapping[str, bytes], code_sha: str, key: bytes,
         **facts: Any) -> bytes:
    """bundle.pack() with the signature of ``signer``. It takes the members, never a
    finished bundle: signing one made elsewhere would give a forged one a real signature."""
    made = bundle.pack(members, code_sha, key, **facts)  # every check of version 4
    if public_text(signer) == bundle.verify_key(key):
        raise bundle.BadKey("the signing key comes from the bundle key")
    start = len(bundle.HEADER) + bundle.NONCE_BYTES
    body = AESGCM(key).decrypt(made[len(bundle.HEADER):start], made[start:],
                               bundle.HEADER)[bundle.SIGNATURE_BYTES:]
    nonce = os.urandom(bundle.NONCE_BYTES)
    return HEADER + nonce + AESGCM(key).encrypt(nonce, signer.sign(HEADER + body) + body, HEADER)


def open_plain(plain: bytes, not_before: str, now: str | None = None) -> bundle.Bundle:
    """For a bundle somebody else decrypted: a pinned key's signature first, then every
    content check of bundle.py."""
    window = bundle._window(not_before, now)
    return bundle._parse(_signed(plain), *window)


def unpack(blob: bytes, key: bytes, not_before: str, now: str | None = None) -> bundle.Bundle:
    """The same for the holder of the bundle key."""
    if bundle.verify_key(key) in PINNED:  # then nothing would be separated
        raise bundle.BadKey("a pinned key comes from the bundle key")
    if len(blob) > bundle.MAX_BUNDLE:
        raise bundle.BundleError("bundle too large")
    start = len(HEADER) + bundle.NONCE_BYTES
    if len(blob) < start + bundle.TAG_BYTES:
        raise bundle.BundleError("bundle truncated")
    if blob[:len(HEADER)] != HEADER:
        raise bundle.BundleError("not a version 5 bundle")
    try:
        plain = AESGCM(key).decrypt(blob[len(HEADER):start], blob[start:], HEADER)
    except InvalidTag:
        raise bundle.AuthenticationFailed(
            "authentication failed: wrong key or altered bundle") from None
    return open_plain(plain, not_before, now)


def _signed(plain: bytes) -> bytes:
    """The body, once a pinned key's signature holds."""
    if not 0 < len(PINNED) <= MAX_PINNED:
        raise bundle.BadKey("no usable verify key is pinned")
    if len(plain) > bundle.MAX_PLAIN:
        raise bundle.BundleError("bundle too large")
    signature, body = plain[:bundle.SIGNATURE_BYTES], plain[bundle.SIGNATURE_BYTES:]
    for public in [bundle.parse_verify_key(text) for text in PINNED]:  # all must be usable
        try:
            Ed25519PublicKey.from_public_bytes(public).verify(signature, HEADER + body)
            return body
        except (InvalidSignature, ValueError):
            continue
    raise bundle.BadSignature("the signature does not match")

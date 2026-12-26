"""Build the private deployment from the encrypted bundle (D-094).

Runs in the private data repository's own workflow (publish-app.yml). It opens the
bundle with the key from the environment, checks it completely, and writes the app's
code and the signed, decrypted bundle to --out. Nothing about the draws is printed.
The app checkout is not the pinned code, so it is only copied, never followed: a link in
it could otherwise pull the key into the deployment. --previous is the signed bundle that
is deployed now; an older one is refused, so the deployment only moves forward.

    LOTTO_BUNDLE_KEY=... python -I -B build.py --bundle draws.lsbundle --app CHECKOUT --out DIR
        [--previous DEPLOYED/private_data/bundle.signed]
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from lotto_studio.data import bundle  # noqa: E402

FLOOR = "2026-12-01T00:00:00Z"
CODE = ("streamlit_app.py", "requirements.txt", "src", ".streamlit")  # nothing else is copied


def build(blob: bytes, key_text: str, app: Path, out: Path,
          previous: bytes | None = None) -> str:
    """The bundle's creation time. Raises before writing anything if a check fails."""
    key = bundle.parse_key(key_text)
    if not blob.startswith(bundle.HEADER):  # the app could not verify an unsigned one
        raise bundle.BundleError("not a signed bundle")
    floor = FLOOR
    if previous is not None:
        public = bundle.parse_verify_key(bundle.verify_key(key))
        floor = bundle.open_plain(previous, public, FLOOR).created_at
    opened = bundle.unpack(blob, key, floor)  # tag, signature, age, contents
    start = len(bundle.HEADER) + bundle.NONCE_BYTES
    plain = bundle.AESGCM(key).decrypt(blob[len(bundle.HEADER):start], blob[start:], bundle.HEADER)
    sources = [app / name for name in CODE]
    if any(p.is_symlink() for source in sources for p in (source, *source.rglob("*"))):
        raise bundle.BundleError("symlink in the app code")
    out.mkdir(parents=True)  # must be new: nothing old is carried over
    for name in CODE:
        source = app / name
        if source.is_dir():
            shutil.copytree(source, out / name, ignore=shutil.ignore_patterns("__pycache__"))
        elif source.is_file():
            shutil.copy2(source, out / name)
    private = out / "private_data"
    private.mkdir()
    (private / "bundle.signed").write_bytes(plain)
    (private / "verify_key").write_text(bundle.verify_key(key) + "\n", "ascii")
    return opened.created_at


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    for name in ("--bundle", "--app", "--out"):
        parser.add_argument(name, required=True, type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args(argv)
    try:
        made = build(args.bundle.read_bytes(), os.environ.get("LOTTO_BUNDLE_KEY", ""),
                     args.app, args.out,
                     args.previous.read_bytes() if args.previous else None)
    except (OSError, ValueError) as exc:  # BundleError is a ValueError
        print(f"FAILED: {type(exc).__name__}", file=sys.stderr)
        return 1
    print(f"built from the bundle of {made}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

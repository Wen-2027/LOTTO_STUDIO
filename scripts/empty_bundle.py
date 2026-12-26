"""Zero-row test bundles for the connection and safety check of the app (D-087 item 1).

    python scripts/empty_bundle.py --out DIR --code-ref SHA

DIR is new or empty and outside any repository; SHA is the full commit of this code.
There is no draw record in them: both games' observation files are the canonical header
alone. Every time in them is the machine's clock when they were packed (D-089): two are
packed seconds apart, and the rest are bytes of the later one altered. No time is made
up, so there is no file dated ahead: that refusal is not measured.
A fresh random test key is made on every run. The production key is never read,
no data directory is opened, and nothing is sent: the files are uploaded by hand to a
separate test private repository. publish() and its seal are not used; it still refuses
a file without rows. This is not product acceptance. Steps: deploy/nas/README.md.
"""
from __future__ import annotations

import argparse
import base64
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402

from lotto_studio.data import bundle  # noqa: E402
from lotto_studio.data.draws import CANONICAL  # noqa: E402
from lotto_studio.data.store import now_utc  # noqa: E402

FILE_NAME = "draws.lsbundle"  # the one file the app reads (blobstore.BUNDLE_NAME)
MEMBER = (",".join(CANONICAL) + "\n").encode()
GAP_SECONDS = 2  # created_at counts whole seconds: the two packs differ in it


def build(key: bytes, code_sha: str) -> tuple[str, dict[str, bytes]]:
    """(minimum time for the app's settings, folder name -> bundle)."""
    members = dict.fromkeys(bundle.MEMBERS, MEMBER)
    minimum = now_utc()  # read before the first pack, so both are at or after it
    earlier = bundle.pack(members, code_sha, key)
    time.sleep(GAP_SECONDS)
    latest = bundle.pack(members, code_sha, key)
    head, start = len(bundle.HEADER), len(bundle.HEADER) + bundle.NONCE_BYTES
    # one bit of the signature, then encrypted as usual: only the server can tell
    plain = bytearray(AESGCM(key).decrypt(latest[head:start], latest[start:], latest[:head]))
    plain[0] ^= 1
    nonce = os.urandom(bundle.NONCE_BYTES)
    return minimum, {
        "1-earlier": earlier,
        "2-latest": latest,
        "3-tampered": latest[:-1] + bytes([latest[-1] ^ 1]),
        "4-bad-signature": latest[:head] + nonce + AESGCM(key).encrypt(
            nonce, bytes(plain), latest[:head]),
        "5-wrong-version": latest[:head - 1] + bytes([latest[head - 1] ^ 1]) + latest[head:],
    }


def _text(key: bytes) -> str:
    return base64.b64encode(key).decode("ascii")


def _check_out(out: Path) -> str:
    """"" if the files may go there, else why not."""
    if out == ROOT or ROOT in out.parents or any(
            (p / ".git").exists() for p in (out, *out.parents)):
        return "輸出目錄不可在任何 git 儲存庫內。"
    if out.exists() and not (out.is_dir() and not any(out.iterdir())):
        return "輸出目錄必須不存在或是空目錄。"
    return ""


def _write_secret(path: Path, text: str) -> None:
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
        stream.write(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="產生零列測試資料包（只驗連線與安全）")
    parser.add_argument("--out", required=True, type=Path,
                        help="新的或空的輸出目錄，不可在 git 儲存庫內")
    parser.add_argument("--code-ref", required=True, help="本程式版本的完整 commit SHA")
    args = parser.parse_args(argv)
    out = args.out.expanduser().resolve()
    if why := _check_out(out):
        print(why)
        return 2
    key, other = os.urandom(bundle.KEY_BYTES), os.urandom(bundle.KEY_BYTES)
    try:
        minimum, files = build(key, args.code_ref)
    except bundle.BundleError:
        print("--code-ref 須為完整的 40 位 commit SHA。")
        return 2
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    for folder, blob in files.items():
        (out / folder).mkdir()
        (out / folder / FILE_NAME).write_bytes(blob)
    _write_secret(out / "test-keys.txt",
                  "僅供零列測試，不是正式金鑰；只存在本機，勿上傳、勿貼到對話或 Issue。\n"
                  f"測試金鑰：{_text(key)}\n另一把金鑰（加密檢查用）：{_text(other)}\n")
    (out / "app-settings.toml").write_text(
        'LOTTO_STUDIO_BUNDLE_REPO = "<擁有者>/<實際建立的測試庫名>"\n'
        f'LOTTO_STUDIO_BUNDLE_MIN_TIME = "{minimum}"\n'
        f'LOTTO_STUDIO_BUNDLE_VERIFY_KEY = "{bundle.verify_key(key)}"\n',
        encoding="utf-8", newline="\n")
    print(f"完成，零列（不含任何開獎紀錄）：{out}")
    print(f"各資料夾內是 {FILE_NAME}（{'、'.join(files)}）；"
          "手動上傳到另一個測試私人庫 main 分支根目錄，不得用正式私人庫。")
    print(f"APP 測試設定：{out / 'app-settings.toml'}（皆非秘密）")
    print(f"測試金鑰只寫在本機檔案 {out / 'test-keys.txt'}，不顯示在畫面、不傳送。")
    print("只驗連線與安全，不是產品驗收。步驟見 deploy/nas/README.md「零列資料包」。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

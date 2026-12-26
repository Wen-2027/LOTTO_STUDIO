"""Zero-row test bundles for the connection and safety check of the app (D-087 item 1).

    python scripts/empty_bundle.py --out DIR     (DIR: new or empty, outside any repository)

There is no draw record in them: both games' observation files are the canonical header
alone. A fresh random test key is made on every run. The production key is never read,
no data directory is opened, and nothing is sent: the files are uploaded by hand to a
separate test private repository. publish() and its seal are not used; it still refuses
a file without rows. This is not product acceptance. Steps: deploy/nas/README.md.
"""
from __future__ import annotations

import argparse
import base64
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402

from lotto_studio.data import bundle  # noqa: E402
from lotto_studio.data.draws import CANONICAL  # noqa: E402

FILE_NAME = "draws.lsbundle"  # the one file the app reads (blobstore.BUNDLE_NAME)
TEST_CODE_SHA = "0" * 40  # no commit: a test bundle says so
MEMBER = (",".join(CANONICAL) + "\n").encode()


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build(key: bytes, now: datetime) -> tuple[str, dict[str, bytes]]:
    """(minimum time for the app's settings, folder name -> bundle)."""
    def packed(offset: timedelta) -> bytes:
        return bundle.pack(dict.fromkeys(bundle.MEMBERS, MEMBER), TEST_CODE_SHA, key,
                           _stamp(now + offset))

    valid = packed(timedelta(minutes=-1))
    head, start = len(bundle.HEADER), len(bundle.HEADER) + bundle.NONCE_BYTES
    # signed wrongly, then encrypted as usual: only the server can tell
    plain = bytearray(AESGCM(key).decrypt(valid[head:start], valid[start:], valid[:head]))
    plain[0] ^= 1
    nonce = os.urandom(bundle.NONCE_BYTES)
    return _stamp(now - timedelta(hours=2)), {
        "1-valid": valid,
        "2-tampered": valid[:-1] + bytes([valid[-1] ^ 1]),
        "3-bad-signature": valid[:head] + nonce + AESGCM(key).encrypt(
            nonce, bytes(plain), valid[:head]),
        "4-older": packed(timedelta(hours=-1)),       # above the minimum: replay only
        "5-expired": packed(timedelta(hours=-3)),     # below the minimum
        "6-future": packed(timedelta(days=7)),
        "7-wrong-version": valid[:head - 1] + b"\x05" + valid[head:],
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
    out = parser.parse_args(argv).out.expanduser().resolve()
    if why := _check_out(out):
        print(why)
        return 2
    key, wrong = os.urandom(bundle.KEY_BYTES), os.urandom(bundle.KEY_BYTES)
    minimum, files = build(key, datetime.now(timezone.utc))
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    for folder, blob in files.items():
        (out / folder).mkdir()
        (out / folder / FILE_NAME).write_bytes(blob)
    _write_secret(out / "test-keys.txt",
                  "僅供零列測試，不是正式金鑰；只存在本機，勿上傳、勿貼到對話或 Issue。\n"
                  f"測試金鑰：{_text(key)}\n錯誤金鑰（加密檢查用）：{_text(wrong)}\n")
    (out / "app-settings.toml").write_text(
        'LOTTO_STUDIO_BUNDLE_REPO = "<擁有者>/<測試庫名>"\n'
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

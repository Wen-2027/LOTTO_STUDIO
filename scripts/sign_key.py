"""Make the NAS's own signing key for version 5 bundles, or show its public half (T-130).

    python -I -B scripts/sign_key.py new PATH       # PATH: a new file, outside any repository
    python -I -B scripts/sign_key.py public PATH

NOT enabled: nothing reads this key yet (deploy/cloud/README.md, T-128; needs D2).
Only the public key is printed; it is not a secret. The private key stays in that file on
the NAS: do not show, copy or back it up. If it is lost, make a new one and pin the new
public key.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.data import bundle, bundle5  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("new", "public"):
        print(__doc__, file=sys.stderr)
        return 2
    path = Path(argv[1]).expanduser().resolve()
    if ROOT in path.parents or any((p / ".git").exists() for p in path.parents):
        print("簽章私鑰不可放在任何 git 儲存庫或程式目錄內。")
        return 2
    try:
        if argv[0] == "new":
            public = bundle5.create_sign_key(path)
        else:
            public = bundle5.public_text(bundle5.load_sign_key(path))
    except FileExistsError:
        print("該檔案已存在，沒有覆寫。")
        return 1
    except bundle.BadKey:
        print("簽章私鑰檔格式不符，或其他使用者可讀（須只有擁有者可讀）。")
        return 1
    except OSError:
        print("無法讀寫該路徑。")
        return 1
    print(f"公鑰（非秘密）：{public}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

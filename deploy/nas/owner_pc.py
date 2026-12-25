"""The Owner's Windows PC side of the NAS (T-41, T-42). Steps are in README.md.

  owner_pc.py prepare --nas \\\\NAS\\SHARE --sha SHA --digest DIGEST [--data DIR]
        check this code, snapshot the accepted data (first installation only) and
        copy both to the share's incoming/ folder, every file checked after copying
  owner_pc.py backup --nas \\\\NAS\\SHARE --to DIR
        copy the newest NAS snapshot here, check every file and drill a restore

Standard library only. It writes to nothing on the NAS but incoming/, deletes no data
and prints no draw numbers. Backup copies are never removed.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "deploy" / "nas")]

from lotto_studio.data.lock import data_lock  # noqa: E402
from lotto_studio.data.snapshot import (  # noqa: E402
    SUMS_NAME, create, read_sums, restore, sha256_file, verify)
from lotto_studio.data.store import now_utc, write_atomic  # noqa: E402
from nas_run import CODE_DIRS, CODE_FILES, code_digest  # noqa: E402

RELEASE = re.compile(r"[0-9]{8}T[0-9]{6}Z(-[0-9]{2})?")


class Stop(Exception):
    """Message for the Owner."""


def share(path: Path) -> Path:
    if not path.is_dir():
        raise Stop(f"打不開 {path}：請先在檔案總管開啟這個位置並登入。")
    return path


def copy_listed(source: Path, target: Path) -> None:
    """Copy a snapshot by its list, so that nothing DSM put in between comes along."""
    for name in [*read_sums(source / SUMS_NAME), SUMS_NAME]:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target / name)


def copy_code(target: Path) -> None:
    """Replace incoming/code by this version (a file of another one would spoil it)."""
    wanted = {p.relative_to(ROOT) for d in CODE_DIRS for p in (ROOT / d).rglob("*")
              if p.is_file() and "__pycache__" not in p.parts}
    wanted |= {Path(name) for name in CODE_FILES}
    if target.is_dir():
        for old in target.rglob("*.py"):
            if old.relative_to(target) not in wanted:
                old.unlink()
    for name in sorted(wanted):
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target / name)


def prepare(nas: Path, sha: str, digest: str, data: Path | None) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", sha) or code_digest(ROOT) != digest:
        raise Stop("這份程式碼與稽核版本不符：請重新下載指令中的版本。")
    print("[1/3] 程式碼與稽核摘要相符", flush=True)
    incoming = share(nas) / "incoming"
    note = {"sha": sha, "digest": digest}
    if data is None:
        print("[2/3] 未指定資料目錄：只更新程式", flush=True)
    else:
        if not all((data / name).exists() for name in ("manifest.jsonl", "raw", "canonical")):
            raise Stop(f"{data} 不是驗收用的資料目錄（應含 manifest.jsonl、raw、canonical）。")
        with data_lock(data):
            taken = create(data, sha)
        release = Path(taken["path"])
        target = incoming / "snapshot" / release.name
        copy_listed(release, target)
        errors = verify(release, taken["sums_sha256"])
        errors += [f"changed: {name}" for name, value in read_sums(release / SUMS_NAME).items()
                   if sha256_file(target / name) != value]
        if errors:
            raise Stop(f"快照檢查未通過（{len(errors)} 項），例如 {errors[0]}")
        note.update(snapshot=release.name, sums_sha256=taken["sums_sha256"])
        zips = sum(1 for name in read_sums(release / SUMS_NAME) if name.startswith("raw/"))
        print(f"[2/3] 驗收資料快照已複製並逐檔核對：原始檔 {zips} 個", flush=True)
    copy_code(incoming / "code")
    if code_digest(incoming / "code") != digest:
        raise Stop("複製到 NAS 的程式碼不完整，請重跑。")
    write_atomic(incoming / "handover.json", json.dumps(note).encode())  # last: marks it complete
    print("[3/3] 已交付到 NAS，可以進行 NAS 端的步驟")


def backup(nas: Path, to: Path) -> None:
    releases = share(nas) / "data" / "releases"
    names = sorted(p.name for p in releases.iterdir() if RELEASE.fullmatch(p.name))
    if not names:
        raise Stop("NAS 上還沒有快照。")
    name = names[-1]
    source, target = releases / name, to / name
    if not target.exists():
        to.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=to, prefix="incomplete-"))
        copy_listed(source, work)
        work.rename(target)
    expect = sha256_file(source / SUMS_NAME)
    with tempfile.TemporaryDirectory(dir=to, prefix="drill-") as drill:  # verifies, then copies
        errors = restore(target, Path(drill) / "data", expect)
    line = {"at": now_utc(), "snapshot": name, "sums_sha256": expect, "errors": len(errors)}
    with (to / "backup_log.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps(line) + "\n")
    if errors:
        raise Stop(f"備份 {name} 檢查未通過（{len(errors)} 項），例如 {errors[0]}")
    print(f"備份 {name}：逐檔雜湊與還原演練通過")


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # there is no console under pythonw
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    pre, bak = sub.add_parser("prepare"), sub.add_parser("backup")
    for command in (pre, bak):
        command.add_argument("--nas", type=Path, required=True)
    pre.add_argument("--sha", required=True)
    pre.add_argument("--digest", required=True)
    pre.add_argument("--data", type=Path)
    bak.add_argument("--to", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            prepare(args.nas, args.sha, args.digest, args.data)
        else:
            backup(args.nas, args.to)
    except (Stop, OSError, ValueError) as exc:
        print(f"停止：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

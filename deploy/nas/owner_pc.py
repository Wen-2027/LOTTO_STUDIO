"""The Owner's Windows PC side of the NAS (T-41, T-42). Steps are in README.md.

  owner_pc.py prepare --nas DIR --sha SHA --digest DIGEST [--data DIR]
        check this code, snapshot the accepted data (first installation only) and
        copy both to DIR/incoming, every file checked after copying
  owner_pc.py backup --ssh USER@NAS --port N --to DIR [--key FILE]
        fetch the newest NAS snapshot, check every file, drill a restore, then keep it.
        Without --key ssh asks for the password; with it nothing is asked
  owner_pc.py backup-key --ssh USER@NAS --port N --key FILE
        make a key that can do nothing on the NAS but send the newest snapshot
  owner_pc.py check-store --repo OWNER/NAME [--save FILE]
        before anything real is sent: do the private repository, the two tokens and the
        key give just the access D-068 allows? Asks for them without showing them, prints
        verdicts only and sends no draw data. --save then fetches the published bundle
        with the read token and checks that the repository holds nothing else but a README

Standard library and the ssh that comes with Windows. It prints no draw numbers and
never deletes or overwrites a backup that was kept.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
from datetime import datetime
from email.message import Message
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
LOGIN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*@[A-Za-z0-9][A-Za-z0-9.-]*")
SHARE = re.compile(r"/volume[0-9]+/[A-Za-z0-9_-]+")
FETCH_TIMEOUT = 1800
# No quotation marks: this is also the forced command of the backup key.
SEND = ("cd {share}/data/releases && r=$(ls -d 2???????T??????Z* | LC_ALL=C sort | tail -n 1)"
        " && tar -cf - $r")
# The key goes to the account's own list; no DSM setting and no permission is changed.
ALLOW = ("test -d ~/ && umask 077 && mkdir -p ~/.ssh && touch ~/.ssh/authorized_keys"
         " && cat >> ~/.ssh/authorized_keys")

GITHUB = "https://api.github.com"  # tests patch it
CODE_REPO = "wen-2027/lotto_studio"  # public: a data token must not reach it
REPO = re.compile(r"[A-Za-z0-9-]{1,39}/(?!\.{1,2}$)[A-Za-z0-9._-]{1,100}")
BUNDLE = "draws.lsbundle"
MAX_BUNDLE = 12 * 1024 * 1024
PASS, FAIL, LOOK = "通過", "未通過", "需人工確認"


class Stop(Exception):
    """Message for the Owner."""


def share(path: Path) -> Path:
    if not path.is_dir():
        raise Stop(f"找不到資料夾 {path}。")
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


def ssh(login: str, port: int, remote: str, key: Path | None = None, **pipes: object) -> int:
    if not LOGIN.fullmatch(login):
        raise Stop("--ssh 的格式是 帳號@NAS位址。")
    command = ["ssh", "-T", "-p", str(port), "-o", "ConnectTimeout=20",
               "-o", "ServerAliveInterval=30"]
    if key:  # unattended: this key only, and never a question
        command += ["-i", str(key), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes"]
        pipes.setdefault("stdin", subprocess.DEVNULL)
    try:
        return subprocess.run([*command, login, remote], timeout=FETCH_TIMEOUT, **pipes).returncode
    except subprocess.TimeoutExpired:
        raise Stop("NAS 連線逾時，請稍後重跑。") from None


def fetch(login: str, port: int, share: str, key: Path | None, into: Path) -> Path:
    """The newest snapshot of the NAS, unpacked below ``into``."""
    packed = into / "sent.tar"
    with packed.open("wb") as out:
        code = ssh(login, port, SEND.format(share=share), key, stdout=out)
    if code or not packed.stat().st_size:
        raise Stop(f"NAS 沒有送出快照（ssh 結束碼 {code}）：請確認連線、密碼或金鑰，以及 NAS 已完成安裝。")
    try:
        with tarfile.open(packed) as tar:  # without modes: read-only files are hard to replace
            tar.extractall(into / "sent", filter=lambda member, path: tarfile.data_filter(
                member, path).replace(mode=None, deep=False))
    except (tarfile.TarError, EOFError) as exc:
        raise Stop(f"NAS 送出的內容不完整（{type(exc).__name__}），請重跑。") from None
    found = list((into / "sent").iterdir())
    if len(found) != 1 or not RELEASE.fullmatch(found[0].name):
        raise Stop("NAS 送出的不是單一快照，請回報。")
    return found[0]


def drill(copy: Path, expect: str, folder: Path) -> list[str]:
    """Check every file of a snapshot, then really restore it to a throwaway place."""
    with tempfile.TemporaryDirectory(dir=folder, prefix="drill-") as place:
        return restore(copy, Path(place) / "data", expect)


def damage(kept: Path) -> list[str]:
    """Problems of a kept backup. One that cannot be read right now (virus scanner, sync
    program) is not damaged: that raises OSError and nothing is moved."""
    def unreadable(exc: OSError) -> None:
        raise exc

    if not verify(kept):
        return []
    for _ in os.walk(kept, onerror=unreadable):
        pass
    if (kept / SUMS_NAME).exists():
        (kept / SUMS_NAME).read_bytes()
    return verify(kept)


def backup(login: str, port: int, share: str, key: Path | None, to: Path) -> None:
    if not SHARE.fullmatch(share):
        raise Stop("--share 的格式是 /volumeN/共用資料夾。")
    to.mkdir(parents=True, exist_ok=True)
    line: dict[str, object] = {"at": now_utc(), "ok": False}
    try:
        # Everything unchecked stays in here and goes with it, whatever happens.
        with tempfile.TemporaryDirectory(dir=to, prefix="unchecked-") as temp:
            fresh = fetch(login, port, share, key, Path(temp))
            name, expect = fresh.name, sha256_file(fresh / SUMS_NAME)
            line.update(snapshot=name, sums_sha256=expect)
            work = Path(temp) / "listed"
            copy_listed(fresh, work)
            errors = drill(work, expect, Path(temp))
            if errors:
                raise Stop(f"{name} 檢查未通過（{len(errors)} 項），沒有存入備份，例如 {errors[0]}")
            kept, note = to / name, ""
            if kept.exists():
                if not damage(kept):
                    if sha256_file(kept / SUMS_NAME) != expect:
                        raise Stop(f"NAS 的 {name} 與既有備份內容不同；既有備份完好，保留不動，請回報。")
                    work = None  # the same snapshot is already here, intact
                else:  # replaced only now that a checked copy is at hand; never deleted
                    aside = Path(tempfile.mkdtemp(dir=to, prefix=f"damaged-{name}-"))
                    kept.rename(aside / name)
                    note = f"；原備份已損壞，移到 {aside.name}"
            if work:
                work.rename(kept)
        line["ok"] = True
        print(f"備份 {name}：逐檔雜湊與還原演練通過{note}")
    except (Stop, OSError, ValueError) as exc:
        line["error"] = str(exc)
        raise
    finally:
        with (to / "backup_log.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(line, ensure_ascii=False) + "\n")


def key_works(login: str, port: int, key: Path) -> bool:
    """Whether the NAS lets this key in; one that can do more than send is refused."""
    with tempfile.TemporaryFile() as out:
        code = ssh(login, port, "echo not-limited", key, stdout=out, stderr=subprocess.DEVNULL)
        out.seek(0)
        if out.read(11) == b"not-limited":
            raise Stop("這把金鑰在 NAS 上沒有受限，不使用：請換一個 --key 檔名重跑，並回報。")
    return code != 255  # 255 is ssh itself: not connected or not let in


def backup_key(login: str, port: int, share: str, key: Path) -> None:
    if not SHARE.fullmatch(share):
        raise Stop("--share 的格式是 /volumeN/共用資料夾。")
    if not key.exists():
        key.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "lotto-backup",
                        "-f", str(key)], check=True)
    if not key_works(login, port, key):
        public = key.with_name(key.name + ".pub").read_text("utf-8").strip()
        line = f'\nrestrict,command="{SEND.format(share=share)}" {public}\n'
        print("[1/2] 登記備份專用金鑰（輸入一次 NAS 密碼）", flush=True)
        if ssh(login, port, ALLOW, input=line.encode()):
            raise Stop("沒有登記成功：密碼錯誤、連線失敗，或此帳號在 NAS 沒有家目錄。"
                       "不要為此更改 DSM 設定，請用手動備份並回報。")
        if not key_works(login, port, key):
            raise Stop("NAS 不接受金鑰登入。不要為此更改 DSM 設定或家目錄權限，也不要重跑，請用手動備份並回報。"
                       "已登記的那一行只能送出快照，可依 README「撤銷」刪除。")
    print("[2/2] 金鑰可用；它在 NAS 上只能送出最新快照")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object) -> None:
        return None  # a token reaches no other host


def github(token: str, path: str, body: dict[str, str] | None = None,
           accept: str = "application/vnd.github+json") -> tuple[int, Message, bytes]:
    """One request to the one fixed host. Status 0: no answer."""
    request = urllib.request.Request(
        GITHUB + path, None if body is None else json.dumps(body).encode(),
        {"Accept": accept, "User-Agent": "bundle-client/1", "Content-Type": "application/json",
         "X-GitHub-Api-Version": "2022-11-28"})
    request.add_unredirected_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=30) as answer:
            return answer.status, answer.headers, answer.read(MAX_BUNDLE + 1)
    except urllib.error.HTTPError as exc:
        with exc:
            return exc.code, exc.headers, b""
    except (OSError, http.client.HTTPException):
        return 0, Message(), b""


def fetched(token: str, path: str) -> object:
    status, _, data = github(token, path)
    try:
        return json.loads(data) if status == 200 else None
    except ValueError:
        return None


def verdict(good: bool, known: bool = True) -> str:
    return PASS if known and good else FAIL if known else LOOK


def may_write(token: str, repo: str) -> bool | None:
    """Tried with a fixed text that no branch or file refers to. None: cannot tell."""
    status = github(token, f"/repos/{repo}/git/blobs",
                    {"content": "permission test", "encoding": "utf-8"})[0]
    return True if status == 201 else False if status in (403, 404) else None


def only_sees(token: str, repo: str) -> str:
    seen = fetched(token, "/user/repos?visibility=private&per_page=100")
    if not isinstance(seen, list):
        return LOOK
    return verdict([str(r.get("full_name", "")).lower() for r in seen] == [repo.lower()])


def only_contents(token: str, repo: str) -> str:
    """Three lists that each need a permission of their own: an answer means too much was given."""
    asked = [github(token, f"/repos/{repo}/{part}?per_page=1")[0]
             for part in ("keys", "hooks", "actions/secrets")]
    if 200 in asked:
        return FAIL
    return verdict(True, all(status in (403, 404) for status in asked))


def lifetime(token: str, repo: str) -> str:
    """For the reader, not a check: tokens without an end are allowed (D-076)."""
    status, headers, _ = github(token, f"/repos/{repo}")
    text = headers.get("github-authentication-token-expiration", "")
    if status != 200:
        return "讀不到，請看 GitHub 權杖頁面"
    if not text:
        return "GitHub 沒有回報到期日，視為永久（D-076）"
    try:
        end = datetime.strptime(text.replace("UTC", "+0000"), "%Y-%m-%d %H:%M:%S %z")
    except ValueError:
        return "有到期日但無法辨識，不是永久"
    return f"{end:%Y-%m-%d} 到期，不是永久；到期後會停止運作"


def check_store(repo: str, save: Path | None) -> int:
    if not REPO.fullmatch(repo):
        raise Stop("--repo 的格式是 擁有者/庫名。")
    print("以下三項貼上時不會顯示（用滑鼠右鍵貼上，再按 Enter）。", flush=True)
    write, read, key = (getpass.getpass(f"{name}：").strip()
                        for name in ("寫入權杖", "讀取權杖", "金鑰"))
    if not all(re.fullmatch(r"[A-Za-z0-9_]{20,255}", token) for token in (write, read)):
        raise Stop("權杖格式不符：請重跑並重新貼上。")
    try:
        key_good = len(base64.b64decode(key, validate=True)) == 32
    except ValueError:
        key_good = False
    about = fetched(read, f"/repos/{repo}")
    known = isinstance(about, dict)
    about = about if known else {}
    people = fetched(read, f"/repos/{repo}/collaborators?per_page=100")
    branch = github(read, f"/repos/{repo}/branches/main")[0]
    reader, writer = may_write(read, repo), may_write(write, repo)
    public = may_write(write, CODE_REPO)
    results = [
        ("兩把權杖不同", verdict(write != read)),
        ("金鑰為 32 位元組", verdict(key_good)),
        ("讀取權杖看得到指定的庫", verdict(
            known and str(about.get("full_name", "")).lower() == repo.lower())),
        ("該庫為私人", verdict(about.get("private") is True)),
        ("不是公開程式庫", verdict(repo.lower() != CODE_REPO)),
        ("沒有發布成網站", verdict(about.get("has_pages") is False, "has_pages" in about)),
        ("預設分支為 main 且已有內容", verdict(
            about.get("default_branch") == "main" and branch == 200)),
        ("協作者只有本人", verdict(isinstance(people, list) and len(people) == 1,
                                isinstance(people, list))),
        ("讀取權杖不能寫入", verdict(reader is False, reader is not None)),
        ("寫入權杖可以寫入", verdict(writer is True, writer is not None)),
        ("寫入權杖不能寫公開程式庫", verdict(public is False, public is not None)),
        ("讀取權杖只看得到這一個私人庫", only_sees(read, repo)),
        ("寫入權杖只看得到這一個私人庫", only_sees(write, repo)),
        ("讀取權杖沒有查到管理類權限", only_contents(read, repo)),
        ("寫入權杖沒有查到管理類權限", only_contents(write, repo)),
    ]
    for name, result in results:
        print(f"{result}｜{name}")
    for name, token in (("讀取權杖", read), ("寫入權杖", write)):
        print(f"期限（不計入通過項數）｜{name}：{lifetime(token, repo)}")
    good = sum(result == PASS for _, result in results)
    print(f"{good}/{len(results)} 項通過；沒有傳送任何開獎資料。")
    if good < len(results):
        return 1
    if save:
        status, _, blob = github(read, f"/repos/{repo}/contents/{BUNDLE}?ref=main",
                                 accept="application/vnd.github.raw+json")
        if status != 200 or not 0 < len(blob) <= MAX_BUNDLE:
            raise Stop("庫中還沒有資料包，或取回失敗。")
        with save.open("xb") as out:  # an existing file is never replaced
            out.write(blob)
        listed = fetched(read, f"/repos/{repo}/contents/?ref=main")
        names = {str(f.get("name")) for f in listed} if isinstance(listed, list) else {""}
        if BUNDLE not in names or names - {BUNDLE, "README.md"}:
            raise Stop("無法確認私人庫只有 README.md 與資料包，請到 GitHub 查看並回報。")
        print("已用讀取權杖取回加密資料包；私人庫只有它與 README.md")
    return 0


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # there is no console under pythonw
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    pre, bak, new, chk = (sub.add_parser(n) for n in (
        "prepare", "backup", "backup-key", "check-store"))
    chk.add_argument("--repo", required=True)
    chk.add_argument("--save", type=Path)
    pre.add_argument("--nas", type=Path, required=True)
    pre.add_argument("--sha", required=True)
    pre.add_argument("--digest", required=True)
    pre.add_argument("--data", type=Path)
    for command in (bak, new):
        command.add_argument("--ssh", required=True)
        command.add_argument("--port", type=int, default=22)
        command.add_argument("--share", default="/volume1/LOTTO_STUDIO")
        command.add_argument("--key", type=Path, required=command is new)
    bak.add_argument("--to", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            prepare(args.nas, args.sha, args.digest, args.data)
        elif args.command == "backup":
            backup(args.ssh, args.port, args.share, args.key, args.to)
        elif args.command == "check-store":
            return check_store(args.repo, args.save)
        else:
            backup_key(args.ssh, args.port, args.share, args.key)
    except (Stop, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"停止：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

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
  owner_pc.py run --sha SHA --digest DIGEST [--drill] [--publish-on]
        everything after a release in one go (D-083): hand over, upgrade with a rollback
        by itself if that fails, send the bundle again, fetch it back and compare it with
        the NAS, collect the evidence of the scheduled runs, write the report. The first
        failure stops it, what is done is skipped the next time. Asks at the start for
        what it needs and keeps no password, token or key

Standard library and the ssh that comes with Windows. It prints no draw numbers and
never deletes or overwrites a backup that was kept.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import getpass
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import webbrowser
from collections.abc import Callable
from datetime import datetime, timezone
from email.message import Message
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "deploy" / "nas")]

from lotto_studio.data.lock import data_lock  # noqa: E402
from lotto_studio.data.snapshot import (  # noqa: E402
    SUMS_NAME, create, read_sums, restore, sha256_file, verify)
from lotto_studio.data.store import now_utc, write_atomic  # noqa: E402
import owner_report  # noqa: E402
from nas_run import (  # noqa: E402
    CODE_DIRS, CODE_FILES, code_digest, data_requirements, hands_off)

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


def typed(ask: Callable[[str], str], prompt: str) -> str:
    """One answer of the Owner. An input that ends or is interrupted at a question is a stop."""
    try:
        return ask(prompt)
    except (EOFError, KeyboardInterrupt):
        print(flush=True)  # the question is still on its line
        raise Stop("輸入中斷，沒有完成；可以重貼指令重跑。") from None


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


def ssh_to(login: str, port: int, terminal: str = "-T") -> list[str]:
    if not LOGIN.fullmatch(login):
        raise Stop("--ssh 的格式是 帳號@NAS位址。")
    return ["ssh", terminal, "-p", str(port), "-o", "ConnectTimeout=20",
            "-o", "ServerAliveInterval=30"]


def ssh(login: str, port: int, remote: str, key: Path | None = None, **pipes: object) -> int:
    command = ssh_to(login, port)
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
    write, read, key = (typed(getpass.getpass, f"{name}：").strip()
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
        take(read, repo, save)
    return 0


def take(read: str, repo: str, save: Path) -> None:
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


# -- everything in one go (D-083) ----------------------------------------------------
# Reads exactly SIZE bytes of the connection: the rest, one line, is for sudo.
RECEIVE = ("import io,sys;sys.stdout.buffer.write("
           "io.BufferedReader(io.FileIO(0),1).read(int(sys.argv[1])))")
CHECKED = ("handover.json", "code/deploy/nas/install.py", "code/deploy/nas/nas_run.py")
LISTED = "printf '%s  %s\\n' {sums} | sha256sum -c > /dev/null 2>&1"
# One connection for all of it. No quotation marks: Windows passes this on.
REMOTE = (
    "{{ cd {share} && n=$(mktemp -d incoming-new.XXXXXX) && python3 -I -c '{receive}' {size}"
    " > $n/send.tar && printf '%s  %s\\n' {tar} $n/send.tar | sha256sum -c > /dev/null"
    " && tar -xmf $n/send.tar -C $n && rm $n/send.tar"
    " && if [ -d incoming ] && (cd incoming && {listed})"
    " && [ $(python3 -I -B incoming/code/deploy/nas/nas_run.py --print-digest) = {digest} ];"
    " then rm -rf $n; else {{ [ ! -e incoming ] || mv incoming"
    " incoming-old.$(date +%Y%m%d%H%M%S); }} && mv $n/incoming incoming && rmdir $n; fi"
    " && cd incoming && {listed} && cd code/deploy/nas && echo LS-SENT"
    " && sudo -k -S -p '' python3 -I -B install.py auto {digest}{drill}; }} 2>&1")
PUBLISH_ON = "cd {share}/incoming && {listed} && cd code/deploy/nas && sudo python3 -I -B install.py publish-on"
TASK = ("$i = Get-ScheduledTask LOTTO_STUDIO_backup -ErrorAction Stop | Get-ScheduledTaskInfo"
        " -ErrorAction Stop; $i.LastRunTime.ToString('yyyy-MM-ddTHH:mm:ss',"
        " [cultureinfo]::InvariantCulture) + ' ' + $i.LastTaskResult")
COPY = "Set-Clipboard ([IO.File]::ReadAllText('{file}')) -ErrorAction Stop"


def powershell(command: str) -> str | None:
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return None if done.returncode else done.stdout.decode("ascii", "replace").strip()


def restore_python(base: Path, digest: str) -> Path:
    """Python with the pinned packages that open a bundle; the README's block shares it."""
    venv = base / "restore-venv"
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    ready = venv / "ready"
    if not ready.exists() or ready.read_text("ascii", "replace").strip() != digest:
        print("準備解開資料包用的 Python 套件（只有第一次或換版本時）", flush=True)
        subprocess.run([sys.executable, "-m", "venv", "--clear", str(venv)], check=True)
        need = venv / "need.txt"
        need.write_text(data_requirements((ROOT / "requirements.txt").read_text("utf-8")), "ascii")
        subprocess.run([str(python), "-m", "pip", "install", "--quiet",
                        "--disable-pip-version-check", "--only-binary=:all:", "--require-hashes",
                        "-r", str(need)], check=True)
        ready.write_text(digest, "ascii")
    return python


class Run:
    """One pass. ``facts`` is all the report is made of; owner_report checks each value."""

    def __init__(self, sha: str, digest: str, base: Path, share: str, drill: bool) -> None:
        self.sha, self.digest, self.base, self.share = sha, digest, base, share
        self.drill = drill
        self.steps: dict[str, object] = {}
        self.facts: dict[str, object] = {"at": now_utc(), "target": sha, "steps": self.steps,
                                         "result": "STOP", "code": 1}
        self.read = self.key = ""

    def start(self) -> None:
        """Everything that can go wrong or must be asked before the NAS is touched."""
        self.steps["check"] = "fail"
        with tempfile.TemporaryDirectory(dir=self.base, prefix="send-") as place:
            with contextlib.redirect_stdout(io.StringIO()):  # it speaks of the NAS, too early
                prepare(Path(place), self.sha, self.digest, None)
            packed = Path(place) / "send.tar"
            with tarfile.open(packed, "w") as tar:
                tar.add(Path(place) / "incoming", "incoming")
            self.tar = packed.read_bytes()
            sums = " ".join(f"{sha256_file(Path(place) / 'incoming' / name)} {name}"
                            for name in CHECKED)
        self.listed = LISTED.format(sums=sums)
        known = self.known()
        self.login, self.port, self.repo = known["ssh"], int(known["port"]), known["repo"]
        self.password = typed(getpass.getpass, "NAS 密碼（sudo 用，不顯示、不儲存）：")
        if not self.password:
            raise Stop("沒有輸入 NAS 密碼。")
        if self.compared().get("sha") != self.sha:
            self.ask("（發布尚未啟用時直接按 Enter）")
        self.steps["check"] = "ok"

    def known(self) -> dict[str, str]:
        """Address and repository, asked once and kept on this PC only."""
        forms = {"ssh": ("NAS 的 帳號@位址", LOGIN), "port": ("SSH 埠", re.compile(r"[0-9]{1,5}")),
                 "repo": ("私人庫（擁有者/庫名）", REPO)}
        try:
            found = json.loads((self.base / "owner.json").read_text("utf-8"))
        except (OSError, ValueError):
            print("第一次使用，請輸入三項連線資料；成功連線後只存在這台電腦，下次不再詢問。")
            found = {name: typed(input, f"{label}：").strip() for name, (label, _) in forms.items()}
        for name, (label, form) in forms.items():
            if not isinstance(found, dict) or not form.fullmatch(str(found.get(name))):
                raise Stop(f"「{label}」格式不符（曾儲存時請刪除 {self.base / 'owner.json'}），請重貼。")
        if found["repo"].lower() == CODE_REPO:
            raise Stop("私人庫不可填公開程式庫。")
        self.found = found
        return found

    def ask(self, note: str = "") -> None:
        """Read token and key, tried at once so that a wrong one stops before the NAS."""
        self.read = typed(getpass.getpass, f"讀取權杖{note}：").strip()
        if not self.read:
            return
        self.key = typed(getpass.getpass, "金鑰：").strip()
        try:
            good = len(base64.b64decode(self.key, validate=True)) == 32
        except ValueError:
            good = False
        if not good or not re.fullmatch(r"[A-Za-z0-9_]{20,255}", self.read):
            raise Stop("權杖或金鑰格式不符，請重貼。")
        about = fetched(self.read, f"/repos/{self.repo}")
        if not isinstance(about, dict) or about.get("private") is not True:
            raise Stop("讀取權杖讀不到指定的私人庫，或該庫不是私人。")
        self.python = restore_python(self.base, self.digest)

    def compared(self) -> dict[str, str]:
        try:
            found = json.loads((self.base / "compared.json").read_text("utf-8"))
        except (OSError, ValueError):
            return {}
        return found if isinstance(found, dict) else {}

    def nas(self) -> None:
        """Hand over and let install.py auto do the rest. Its output is shown, not kept."""
        self.steps["send"] = "fail"
        remote = REMOTE.format(
            share=self.share, receive=RECEIVE, size=len(self.tar), digest=self.digest,
            tar=hashlib.sha256(self.tar).hexdigest(), listed=self.listed,
            drill=" drill" if self.drill else "")
        print("連線到 NAS，請輸入登入密碼（不顯示）", flush=True)
        result: object = None
        with subprocess.Popen([*ssh_to(self.login, self.port), self.login, remote],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as nas:
            try:
                nas.stdin.write(self.tar + self.password.encode() + b"\n")
                nas.stdin.close()
            except OSError:
                pass  # not let in, or stopped before: the exit code tells
            for raw in nas.stdout:
                line = raw.decode("utf-8", "replace").rstrip()
                if line == "LS-SENT":
                    self.steps.update(send="ok", upgrade="unknown")
                    write_atomic(self.base / "owner.json", json.dumps(self.found).encode())
                elif line.startswith("LS-RESULT "):
                    result = json.loads(line.partition(" ")[2])
                else:
                    print(f"  NAS｜{line}", flush=True)
        if self.steps["send"] != "ok":
            raise Stop(f"沒有連上 NAS 或傳送未完成（結束碼 {nas.returncode}）；使用中的版本沒有變動。")
        if not isinstance(result, dict):
            self.facts["code"] = nas.returncode or 1
            raise Stop("沒有收到 NAS 的結果：密碼（sudo）錯誤或連線中斷。可以重貼，已完成的會略過。")
        del self.steps["upgrade"]
        self.steps.update({name: end for name, end in result.pop("steps", {}).items()
                           if name in owner_report.STEPS})
        self.facts.update({name: result[name] for name in (
            "old", "now", "service", "others", "games", "problems", "updates", "daily", "held",
            "monitor", "watch") if name in result})
        if nas.returncode:
            self.facts["code"] = nas.returncode
            raise Stop("NAS 端沒有完成，原因見上方；後面的步驟都沒有做。")

    def publish_on(self) -> None:
        """The three settings are typed into the NAS itself, as in the README's block."""
        print("啟用發布：請依序輸入 NAS 登入密碼、sudo 密碼，再貼庫名、寫入權杖、金鑰", flush=True)
        self.steps["publish"] = "fail"
        remote = PUBLISH_ON.format(share=self.share, listed=self.listed)
        if subprocess.run([*ssh_to(self.login, self.port, "-t"), self.login, remote]).returncode:
            raise Stop("發布設定沒有存入，原因見上方。")
        done = {name: end for name, end in self.steps.items()
                if name in ("upgrade", "drill") and end == "ok"}
        old = self.facts.get("old")
        self.nas()
        self.steps.update(done)
        self.facts["old"] = old

    def compare(self) -> None:
        games = self.facts.get("games")
        want = {game: games[game].get("sha256") for game in ("L", "P")} \
            if isinstance(games, dict) and {"L", "P"} <= set(games) else {}
        if self.steps.get("publish") == "off":
            self.steps.update(fetch="off", compare="off")
            return
        if self.steps.get("publish") == "skip" and self.compared() == {"sha": self.sha, **want}:
            self.steps.update(fetch="skip", compare="skip")
            return
        self.steps["fetch"] = "fail"
        if not self.read:
            self.ask()
            if not self.read:
                raise Stop("沒有讀取權杖，無法取回比對。")
        for wait in (0, 20, 20):  # the service may still answer with the file before
            time.sleep(wait)
            with tempfile.TemporaryDirectory(dir=self.base, prefix="restored-") as place:
                take(self.read, self.repo, Path(place) / BUNDLE)
                self.steps.update(fetch="ok", compare="fail")
                done = subprocess.run(
                    [str(self.python), "-I", "-B", str(ROOT / "scripts" / "data_cli.py"), "unpack",
                     "--bundle", str(Path(place) / BUNDLE), "--to", str(Path(place) / "data")],
                    env={**os.environ, "LOTTO_BUNDLE_KEY": self.key},
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
                if done.returncode:
                    raise Stop("資料包解不開：金鑰不符或內容損壞。")
                seen = {game: sha256_file(Path(place, "data", "observations", f"draws_{game}.csv"))
                        for game in ("L", "P")}
            if seen == want:
                write_atomic(self.base / "compared.json",
                             json.dumps({"sha": self.sha, **want}).encode())
                self.steps["compare"] = "ok"
                print("取回的資料與 NAS 逐位元組相同（SHA-256）；解開的檔案已刪除")
                return
        raise Stop("取回的資料與 NAS 不同，請回報。")

    def evidence(self, kept: Path) -> None:
        """The scheduled backup of this PC: when, and how it ended."""
        found = re.fullmatch(r"(\S+) ([0-9]+)", powershell(TASK) or "")
        self.facts["task"] = [found[1], int(found[2])] if found else None
        rows = []
        try:
            for line in (kept / "backup_log.jsonl").read_text("utf-8").splitlines()[-3:]:
                row = json.loads(line)
                rows.append([row["at"], "ok" if row["ok"] is True else "failed"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.facts["backups"] = rows

    def report(self) -> None:
        text = owner_report.text(self.facts)
        file = self.base / f"report-{re.sub('[^0-9TZ]', '', str(self.facts['at']))}.txt"
        write_atomic(file, text.encode())
        copied = powershell(COPY.format(file=str(file).replace("'", "''"))) is not None
        link, whole = owner_report.address(text, self.facts["at"])
        print(f"\n----- 驗收報告（已存成 {file}{'，並已複製到剪貼簿' if copied else ''}）-----\n{text}-----")
        print("瀏覽器會開啟已填好的 GitHub 新 Issue：看過內容後按一次送出（Create）；本程式不會自動送出。"
              + ("" if whole else "內容較長：先在內文欄按 Ctrl+A、Ctrl+V。"))
        if not webbrowser.open(link):
            print(f"瀏覽器沒有開啟，請自行開啟 {owner_report.ISSUE} 並貼上報告。")


def run(sha: str, digest: str, base: Path, share: str, drill: bool, enable: bool,
        kept: Path) -> int:
    if hands_off(datetime.now(timezone.utc)):
        raise Stop("現在是保留時段（台北 19:15～20:15、00:15～04:30），沒有開始，請稍後重貼。")
    if not SHARE.fullmatch(share):
        raise Stop("--share 的格式是 /volumeN/共用資料夾。")
    it = Run(sha, digest, base, share, drill)
    try:
        it.start()
        it.nas()
        if enable and it.steps.get("publish") == "off":
            it.publish_on()
        it.compare()
        it.facts.update(result="OK", code=0)
    except (Stop, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"停止：{exc}", file=sys.stderr, flush=True)
    finally:
        it.read = it.key = it.password = ""
    it.evidence(kept)
    it.report()
    return 0 if it.facts["result"] == "OK" else 1


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # there is no console under pythonw
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    pre, bak, new, chk, one = (sub.add_parser(n) for n in (
        "prepare", "backup", "backup-key", "check-store", "run"))
    for name in ("--sha", "--digest"):
        one.add_argument(name, required=True)
    for name in ("--drill", "--publish-on"):
        one.add_argument(name, action="store_true")
    one.add_argument("--share", default="/volume1/LOTTO_STUDIO")
    one.add_argument("--work", type=Path, default=ROOT.parent)
    one.add_argument("--kept", type=Path, default=Path("C:/LOTTO_BACKUP"))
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
        elif args.command == "run":
            return run(args.sha, args.digest, args.work, args.share, args.drill,
                       args.publish_on, args.kept)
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

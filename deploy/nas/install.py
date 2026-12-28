"""NAS installer (T-41). Run as root on the NAS; steps for the Owner are in README.md.

  install.py check DIGEST    preflight only: changes nothing, starts no container
  install.py install DIGEST  check, then code, packages, accepted data, updater, verify
  install.py verify          prove that the installed version works (safe at any time)
  install.py rollback        back to the previous version; without one, stop the updater.
                             After an unfinished installation: keep the version in use
  install.py publish-on      ask for repository, write token and key; restart the updater.
  install.py deploy-on       refused (T-146): it would send the data unencrypted
  install.py publish-off     forget them; nothing is sent from then on
  install.py auto DIGEST [drill]
                             for owner_pc.py run: upgrade if needed (drill: also back and
                             forth once), go back by itself if that fails, send the bundle
                             again if publishing is on, collect the facts of the report

DIGEST is the audited code digest. It comes from the Owner's command, not from the shared
folder, which the Owner's account (and whatever runs under it) can write to.
Standard library only and Python 3.8 syntax: DSM runs it, not the container. It
touches nothing outside the shared folder it lies in and no container but those of its
own Compose project, deletes no data, opens no port and changes no DSM setting.
Every step can be repeated; the first failure stops the run.
"""
from __future__ import annotations

import contextlib
import getpass
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.dont_write_bytecode = True  # this tree is mounted into the container as it is
# By path: with this folder on sys.path, any file in it could stand in for a module.
_spec = importlib.util.spec_from_file_location(
    "lotto_nas_run", str(Path(__file__).resolve().with_name("nas_run.py")))
nas_run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nas_run)
CODE_DIRS, CODE_FILES = nas_run.CODE_DIRS, nas_run.CODE_FILES
code_digest, data_requirements = nas_run.code_digest, nas_run.data_requirements

PROJECT = "lotto-studio-nas"
ID = 61041  # user and group number of the containers; no DSM account has it (checked)
COMPOSE_FILE = "deploy/nas/compose.yml"
MARK = "LS-RESULT "  # starts the one line owner_pc.py run reads
MONITOR = "LOTTO_STUDIO_monitor"  # the Owner's task in DSM
SCHEDULER = "/usr/syno/bin/synoschedtask"
NO_TASK = ("no_answer", "no_task")
WATCH = ("/usr/local/bin/docker exec lotto-studio-nas_updater_1 /deps/venv/bin/python -I -B "
         "/app/scripts/data_cli.py --data-dir /data status")  # what the task runs (README.md)
BUSY = (19 * 60 + 45, 20 * 60 + 15)  # minutes of the day (Taipei) kept free for other work
LEAD = 30  # a whole installation must not start this many minutes before that either
MIN_DISK, MIN_MEMORY = 5 * 10**9, 10**9
TIMEOUT = 3600  # nas_run.py --once may run two commands of 1800 s
# The sites an update asks -> a part of its path, for entries of versions that did not name them.
SITES = {"data.gov.tw": "/qc_download/", "gaze.nta.gov.tw": "/ntaOpenApi/",
         "cdn.taiwanlottery.com.tw": "/LottoResult/", "lotto.ctbcbank.com": "/result_all.htm"}
SHARE = re.compile(r"/volume[0-9]+/[^/]+")
RELEASE = re.compile(r"[0-9]{8}T[0-9]{6}Z(-[0-9]{2})?")
PUBLISHING = {  # what the Owner types, and its form; no character special to Compose
    "LOTTO_STUDIO_BUNDLE_REPO": ("私人庫（擁有者/庫名）", r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}"),
    "LOTTO_STUDIO_BUNDLE_WRITE_TOKEN": ("寫入權杖（不顯示）", r"[A-Za-z0-9_]{20,255}"),
    "LOTTO_BUNDLE_KEY": ("金鑰（不顯示）", r"[A-Za-z0-9+/]{43}="),
}
DEPLOYING = {  # the app's private deployment repository (D-097); optional, on top of the above
    "LOTTO_STUDIO_DEPLOY_REPO": ("部署庫（帳號/庫名）", r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}"),
    "LOTTO_STUDIO_DEPLOY_TOKEN": ("部署庫寫入權杖（不顯示）", r"[A-Za-z0-9_]{20,255}"),
}
# Old seccomp profiles break threads in newer images: start one before anything else.
PROBE = """
import threading
seen = []
thread = threading.Thread(target=seen.append, args=(1,)); thread.start(); thread.join()
import numpy, pandas
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
box = AESGCM(bytes(32))
assert seen == [1] and box.decrypt(bytes(12), box.encrypt(bytes(12), b"x", None), None) == b"x"
assert pandas.Series(numpy.arange(4)).sum() == 6
print("ok")
"""


class Stop(Exception):
    """A step failed or was refused; the message is for the Owner."""


def typed(ask, prompt: str) -> str:
    """One answer of the Owner. An input that ends or is interrupted at a question is a stop."""
    try:
        return ask(prompt)
    except (EOFError, KeyboardInterrupt):
        print(flush=True)  # the question is still on its line
        raise Stop("輸入中斷，沒有變更任何設定；可以重跑同一個指令。") from None


def guard_time(lead: int = 0, now: datetime | None = None) -> None:
    local = (now or datetime.now(timezone.utc)).astimezone(timezone(timedelta(hours=8)))
    minute = local.hour * 60 + local.minute
    if BUSY[0] - lead <= minute < BUSY[1]:
        raise Stop("現在是保留給 NAS 其他工作的時段，不執行。請於 20:15 後再試。")


class Deaf:
    """Standard output of auto: a lost connection must not end it half way."""

    def __init__(self, out) -> None:
        self.out = out

    def write(self, text: str) -> int:
        try:
            self.out.write(text)
        except OSError:
            pass
        return len(text)

    def flush(self) -> None:
        try:
            self.out.flush()
        except OSError:
            pass


def outcome(entry: dict) -> list:
    """[time, result word, site or None, HTTP status or None] of a log entry; no other text."""
    said = entry.get("detail")
    said = said if isinstance(said, str) else ""  # a run that ended well has a table here
    code = re.search(r"HTTP ([0-9]{3})(?![0-9])", said)
    return [entry["at"], entry["status"],
            next((site for site, path in SITES.items() if site in said or path in said), None),
            int(code[1]) if code else None]


def recent_runs(log: Path) -> list:
    """``outcome`` of the last 4 lines of update_log.jsonl; a line that cannot be read (a
    write cut off) is told as "unreadable", with no time."""
    lines = log.read_text("utf-8", "replace").splitlines()[-4:] if log.exists() else []
    runs = []
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            runs.append(["", "unreadable", None, None])
        else:
            runs.append(outcome(entry))
    return runs


def not_code(folder: str, names: list[str]) -> list[str]:
    """For copytree: only what code_digest covers is deployed, so .py files; no links."""
    paths = [Path(folder, name) for name in names]
    return [p.name for p in paths if p.is_symlink() or not (p.is_dir() or p.suffix == ".py")]


class Nas:
    def __init__(self, root: Path, source: Path, digest: str = "") -> None:
        self.root, self.source = root, source  # shared folder; code tree this file is in
        self.digest = digest  # the audited one, for check and install
        self.config = root / "config" / "nas.env"
        self.previous = root / "config" / "nas.env.previous"
        self.pending = root / "config" / "nas.env.new"  # left by an unfinished installation
        path = os.pathsep.join([os.environ.get("PATH", ""), "/usr/local/bin", "/usr/bin"])
        self.docker = shutil.which("docker", path=path) or ""
        self.compose_bin = shutil.which("docker-compose", path=path) or ""
        self.facts: dict = {"steps": {}}  # of auto; never a message, name, path or setting

    # -- commands ----------------------------------------------------------------
    def run(self, command: list[str], ok: tuple[int, ...] = (0,),
            extra: dict[str, str] | None = None) -> str:
        # Compose prefers the caller's variables to the settings file: pass none of ours.
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("LOTTO_", "COMPOSE_"))}
        # `docker-compose run` looks for `docker` itself, and sudo's PATH may lack its folder.
        if self.docker:  # an empty entry would mean the current folder
            clean["PATH"] = os.pathsep.join(
                [os.path.dirname(self.docker), clean.get("PATH", os.defpath)])
        try:
            done = subprocess.run(command, stdin=subprocess.DEVNULL, timeout=TIMEOUT,
                                  env={**clean, **(extra or {})},
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except (OSError, subprocess.SubprocessError) as exc:
            raise Stop(f"指令無法完成（{type(exc).__name__}）") from None
        self.ended = done.returncode
        if done.returncode not in ok:
            tail = "\n".join((done.stderr + done.stdout).decode("utf-8", "replace").strip().splitlines()[-8:])
            raise Stop(f"指令失敗，結束碼 {done.returncode}\n{tail}".rstrip())
        return done.stdout.decode("utf-8", "replace")

    def compose(self, env: Path, *args: str, ok: tuple[int, ...] = (0,)) -> str:
        guard_time()
        file = self.code(env) / COMPOSE_FILE
        return self.run([self.compose_bin, "-p", PROJECT, "--env-file", str(env), "-f", str(file),
                         *args], ok)

    def python(self, env: Path, *args: str, ok: tuple[int, ...] = (0,),
               volumes: tuple[str, ...] = ()) -> str:
        """Python of the packages, in a throwaway container like the updater's."""
        mounts = [part for volume in volumes for part in ("-v", volume)]
        return self.compose(env, "run", "--rm", "-T", *mounts, "updater",
                            "/deps/venv/bin/python", "-I", "-B", *args, ok=ok)

    def cli(self, env: Path, *args: str, ok: tuple[int, ...] = (0,),
            volumes: tuple[str, ...] = ()) -> str:
        return self.python(env, "/app/scripts/data_cli.py", "--data-dir", "/data", *args,
                           ok=ok, volumes=volumes)

    # -- state -------------------------------------------------------------------
    @staticmethod
    def settings(env: Path) -> dict[str, str]:
        lines = env.read_text("utf-8").splitlines()
        return dict(line.split("=", 1) for line in lines if "=" in line and line[:1] != "#")

    def code(self, env: Path) -> Path:
        return self.root / "code" / self.settings(env)["LOTTO_CODE_SHA"]

    def handover(self) -> dict[str, str]:
        """What owner_pc.py prepare left next to the code; checked against that code."""
        try:
            note = json.loads((self.root / "incoming" / "handover.json").read_text("utf-8"))
            sha = str(note["sha"])
        except (OSError, ValueError, KeyError, TypeError):
            raise Stop("incoming/handover.json 不存在或無法讀取：請重跑電腦端的 prepare。") from None
        if not re.fullmatch(r"[0-9a-f]{40}", sha) or code_digest(self.source) != self.digest:
            raise Stop("程式碼與稽核版本不符：請確認指令中的摘要，並重跑電腦端的 prepare。")
        return {**note, "digest": self.digest}

    def others(self) -> dict[str, list[str]]:
        """Containers of other projects, stopped ones too: id -> running, paused, started at.
        Only numbers of them are ever shown."""
        for attempt in range(3):  # one that goes between the two commands is an error of inspect
            ids = self.run([self.docker, "ps", "-a", "-q", "--no-trunc"]).split()
            try:
                rows = self.run([self.docker, "inspect", "--type", "container", "--format",
                                 "{{.Id}}\t{{.State.Running}}\t{{.State.Paused}}\t{{.State.StartedAt}}"
                                 '\t{{index .Config.Labels "com.docker.compose.project"}}',
                                 *ids]) if ids else ""
                break
            except Stop:
                if attempt == 2:
                    raise Stop("讀不到其他容器的狀態。") from None
        cells = [row.split("\t") for row in rows.splitlines()]
        if any(len(c) != 5 for c in cells):
            raise Stop("讀不到其他容器的狀態。")
        return {c[0]: c[1:4] for c in cells if c[4] != PROJECT}

    # -- check -------------------------------------------------------------------
    def check(self) -> None:
        guard_time(LEAD)
        if os.geteuid() != 0:
            raise Stop("需要 root：請用 sudo 執行。")
        machine = os.uname()
        if machine.machine != "x86_64":
            raise Stop(f"CPU 架構 {machine.machine} 不支援（需要 x86_64）。")
        if not SHARE.fullmatch(str(self.root)):
            raise Stop("程式不在 NAS 共用資料夾的預期位置（/volumeN/共用資料夾/incoming/code）。")
        disk = shutil.disk_usage(str(self.root)).free
        memory = int(re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())[1])
        print(f"位置 {self.root}；核心 {machine.release}；Python {sys.version.split()[0]}")
        print(f"可用空間 {disk / 1e9:.0f} GB；可用記憶體 {memory * 1024 / 1e9:.1f} GB")
        if disk < MIN_DISK or memory * 1024 < MIN_MEMORY:
            raise Stop("可用空間（5 GB）或可用記憶體（1 GB）不足。")
        for name in ("passwd", "group"):
            lines = Path("/etc", name).read_text("utf-8", "replace").splitlines()
            if any(line.split(":")[2:3] == [str(ID)] for line in lines):
                raise Stop(f"編號 {ID} 已被 NAS 帳號使用，請回報。")
        if not self.docker or not self.compose_bin:
            raise Stop("找不到 docker 或 docker-compose：請確認套件中心的 Docker 已安裝並啟動。")
        info = json.loads(self.run([self.docker, "info", "--format", "{{json .}}"]))
        compose = self.run([self.compose_bin, "version", "--short"]).strip()
        print(f"Docker {info['ServerVersion']}；Compose {compose}；支援：" + "、".join(
            f"{label}={'是' if info.get(key) else '否'}" for label, key in (
                ("記憶體上限", "MemoryLimit"), ("CPU 權重", "CPUShares"),
                ("CPU 上限", "CpuCfsQuota"), ("程序數上限", "PidsLimit"))))
        self.no_conflict()
        note = self.handover()
        print(f"程式版本 {note['sha']}：與稽核摘要相符")
        if not self.has_data():
            self.snapshot_source(note)
            print("驗收資料快照：清單相符")
        used = self.settings(self.config) if self.config.exists() else {}
        print("發布設定：" + ("有（更新服務會傳送加密資料包；未經通知啟用時請執行 publish-off）"
                          if any(used.get(name) for name in PUBLISHING) else "無（不傳送資料）"))
        self.run([self.compose_bin, "-p", PROJECT, "-f", str(self.source / COMPOSE_FILE),
                  "config", "-q"], extra=self.managed(note))

    def no_conflict(self) -> None:
        rows = self.run([self.docker, "ps", "-a", "--filter", f"name={PROJECT}", "--format",
                         '{{.Label "com.docker.compose.project.working_dir"}}'])
        rows += self.run([self.docker, "ps", "-a", "--filter",
                          f"label=com.docker.compose.project={PROJECT}", "--format",
                          '{{.Label "com.docker.compose.project.working_dir"}}'])
        if any(not row.startswith(f"{self.root}/") for row in rows.splitlines()):
            raise Stop(f"已有不屬於本資料夾的容器使用名稱 {PROJECT}，不處理，請回報。")

    def clear_leftovers(self) -> None:
        """Remove throwaway containers an interrupted run of ours left; they hold no data."""
        mine = [f"label=com.docker.compose.project={PROJECT}", "label=com.docker.compose.oneoff=True"]
        for state in ("created", "exited", "dead"):
            filters = [part for f in [*mine, f"status={state}"] for part in ("--filter", f)]
            for box in self.run([self.docker, "ps", "-a", "-q", *filters]).split():
                self.run([self.docker, "rm", box])  # no -f: a running one is refused

    # -- install -----------------------------------------------------------------
    def own(self, path: Path, owner: int, directory: int, file: int) -> None:
        """Set owner and mode one by one: on DSM chmod also ends the inherited share ACL.

        Links are never followed: those of a venv point out of the shared folder.
        """
        for item in [path, *path.rglob("*")]:
            os.chown(str(item), owner, owner, follow_symlinks=False)
            if not item.is_symlink():
                item.chmod(directory if item.is_dir() else file)

    def place_code(self, note: dict[str, str]) -> None:
        target = self.root / "code" / note["sha"]
        if not target.exists():
            target.parent.mkdir(exist_ok=True)
            work = Path(tempfile.mkdtemp(dir=str(target.parent), prefix="incomplete-"))
            for name in CODE_DIRS:
                shutil.copytree(str(self.source / name), str(work / name), ignore=not_code)
            for name in CODE_FILES:
                shutil.copyfile(str(self.source / name), str(work / name))
            self.own(work, 0, 0o755, 0o644)
            work.rename(target)
        if code_digest(target) != note["digest"]:
            raise Stop("NAS 上的程式碼與稽核摘要不符，不使用。")

    def managed(self, note: dict[str, str]) -> dict[str, str]:
        packages = data_requirements((self.source / "requirements.txt").read_text("utf-8"))
        image = re.search(r"image: (\S+)", (self.source / COMPOSE_FILE).read_text("utf-8"))[1]
        return {"LOTTO_ROOT": str(self.root), "LOTTO_UID": str(ID), "LOTTO_GID": str(ID),
                "LOTTO_CODE_SHA": note["sha"], "LOTTO_CODE_DIGEST": note["digest"],
                "LOTTO_DEPS": hashlib.sha256((image + packages).encode()).hexdigest()[:16]}

    def write_settings(self, note: dict[str, str]) -> None:
        """The new settings, not active yet. Lines this program does not manage are kept."""
        kept = self.settings(self.config) if self.config.exists() else {}
        config = self.config.parent
        config.mkdir(exist_ok=True)
        os.chown(str(config), 0, 0)
        config.chmod(0o700)
        self.save(self.pending, {**kept, **self.managed(note)})

    @staticmethod
    def save(target: Path, values: dict[str, str]) -> None:
        handle, name = tempfile.mkstemp(dir=str(target.parent), prefix="new-")  # mode 600
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.writelines(f"{key}={value}\n" for key, value in values.items())
        os.replace(name, str(target))

    def install_packages(self, env: Path) -> None:
        data = self.root / "data"
        if not data.exists():  # else Docker would make it, as root
            data.mkdir()
            self.own(data, ID, 0o755, 0o644)
        folder = self.root / "deps" / self.settings(env)["LOTTO_DEPS"]
        done = folder / "installed"  # written only after the packages were really used
        if not done.exists():
            folder.mkdir(parents=True, exist_ok=True)
            self.own(folder, ID, 0o755, 0o755)
            self.compose(env, "run", "--rm", "-T", "setup")
        if self.python(env, "-c", PROBE).strip() != "ok":
            raise Stop("套件自我測試沒有通過。")
        done.touch()

    def snapshot_source(self, note: dict[str, str]) -> tuple[Path, list[str]]:
        """The handed-over snapshot and its files; the sum list must be the noted one."""
        name = str(note.get("snapshot", ""))
        if not RELEASE.fullmatch(name):
            raise Stop("尚未交付驗收資料快照：請在電腦端的 prepare 加上資料目錄。")
        source = self.root / "incoming" / "snapshot" / name
        try:
            raw = (source / "SHA256SUMS").read_bytes()
        except OSError:
            raise Stop("驗收資料快照不完整：請重跑電腦端的 prepare。") from None
        files = [line.partition("  ")[2] for line in raw.decode("utf-8").splitlines()]
        if hashlib.sha256(raw).hexdigest() != note.get("sums_sha256") or any(
                ".." in f.split("/") or f.startswith("/") for f in files):
            raise Stop("驗收資料快照的清單與電腦端記錄不符：請重跑電腦端的 prepare。")
        return source, [*files, "SHA256SUMS"]

    def has_data(self) -> bool:
        return (self.root / "data" / "manifest.jsonl").exists()

    def restore_data(self, env: Path, note: dict[str, str]) -> None:
        """Only on the first installation: data that exists is never replaced."""
        if self.has_data():
            print("  已有資料目錄，保留不動")
            return
        source, files = self.snapshot_source(note)
        # Listed files only: DSM may have put its own folders in between.
        seed = Path(tempfile.mkdtemp(dir=str(self.root), prefix="seed-"))
        for name in files:
            (seed / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(str(source / name), str(seed / name))
        self.own(seed, 0, 0o755, 0o444)
        work = Path(tempfile.mkdtemp(dir=str(self.root), prefix="restoring-"))
        self.own(work, ID, 0o755, 0o644)
        self.cli(env, "restore", "--snapshot", "/seed", "--to", "/restore/data",
                 "--expect", note["sums_sha256"],
                 volumes=(f"{seed}:/seed:ro", f"{work}:/restore"))
        (work / "data").rename(self.root / "data")  # fails unless that is still empty
        work.rmdir()

    def switch(self, env: Path) -> None:
        self.compose(env, "up", "-d", "--no-deps", "updater")
        if self.config.exists() and self.code(self.config) != self.code(env):
            # a copy: cut off here or later, the settings in use (with publishing) are still there
            self.save(self.previous, self.settings(self.config))
        code = self.code(env)
        os.replace(str(env), str(self.config))
        link = self.root / "current.new"
        if link.is_symlink():
            link.unlink()
        link.symlink_to(f"code/{code.name}")
        os.replace(str(link), str(self.root / "current"))

    def install(self) -> None:
        before: dict[str, list[str]] = {}
        note: dict[str, str] = {}
        env = self.pending
        steps = (
            ("前置檢查", self.check),
            ("記錄其他容器狀態", lambda: before.update(self.others())),
            ("放置程式碼", lambda: self.place_code(note)),
            ("寫入設定", lambda: (self.write_settings(note), self.clear_leftovers())),
            ("下載映像", lambda: self.compose(env, "pull", "updater")),
            ("安裝並測試套件", lambda: self.install_packages(env)),
            ("還原驗收資料", lambda: self.restore_data(env, note)),
            ("啟動更新服務", lambda: self.switch(env)),
            ("驗證", self.verify),
            ("確認其他容器未受影響", lambda: self.unchanged(before)),
        )
        done: list[str] = []
        for name, step in steps:
            print(f"[{len(done) + 1}/{len(steps)}] {name}", flush=True)
            try:
                if name == "放置程式碼":
                    note.update(self.handover())
                step()
            except (Stop, OSError) as exc:
                raise Stop(f"「{name}」未完成：{exc}\n已完成：{'、'.join(done) or '無'}。"
                           "沒有刪除任何資料；排除原因後重跑同一個指令即可。\n"
                           + self.advice(name, "啟動更新服務" in done)) from None
            done.append(name)

    def advice(self, step: str, switched: bool) -> str:
        if switched:
            return "新版已啟用。要回到前一版（沒有前一版則停用更新服務）：執行 rollback。"
        if step == "啟動更新服務":
            return "切換沒有完成。要確保原版本在執行（首次安裝則停用更新服務）：執行 rollback。"
        return ("使用中的版本沒有變動，仍照常執行，不需要 rollback。" if self.config.exists()
                else "更新服務尚未啟動，不需要 rollback。")

    def unchanged(self, before: dict[str, list[str]]) -> None:
        """Every other container is still there, and one that ran does so without a break.
        Other projects may go on working: what they added since is counted, no failure."""
        now = self.others()
        gone = sum(box not in now for box in before)
        broken = sum(box in now and state[0] == "true" and now[box] != state
                     for box, state in before.items())
        new = sum(box not in before for box in now)
        self.facts["others"] = [gone, broken, new]
        told = f"消失 {gone} 個；停止、暫停或重啟 {broken} 個；新增 {new} 個"
        if gone or broken:
            raise Stop(f"原有的其他容器在這段期間有變動（{told}）。本程式沒有操作它們，請自行確認。")
        print(f"  原有的其他容器 {len(before)} 個：{told}（新增不算變動）")

    # -- verify, rollback --------------------------------------------------------
    def active(self) -> Path:
        if not self.config.exists():
            raise Stop("尚未安裝。")
        return self.config

    @staticmethod
    def accounts() -> list[tuple[int, int, list[int]]]:
        """(user, group, all groups) of every account of the NAS but root."""
        rows = [line.split(":") for line in
                Path("/etc/passwd").read_text("utf-8", "replace").splitlines()]
        return [(int(row[2]), int(row[3]), os.getgrouplist(row[0], int(row[3])))
                for row in rows if len(row) > 3 and int(row[2])]

    def root_only(self) -> None:
        """The settings hold secrets. Really tried as every account of the NAS: DSM may
        grant by an ACL what the mode does not show."""
        files = [self.config.parent, *(f for f in (self.config, self.previous, self.pending)
                                       if f.exists())]
        bad = any(f.stat().st_uid or f.stat().st_mode & 0o077 for f in files)
        own = os.getgroups()
        for uid, gid, groups in [(ID, ID, []), *self.accounts()]:
            try:
                os.setgroups(groups)
                os.setegid(gid)
                os.seteuid(uid)
                for file in files:
                    try:
                        os.close(os.open(str(file), os.O_RDONLY))
                        bad = True
                    except PermissionError:
                        pass
            finally:
                os.seteuid(0)
                os.setegid(0)
                os.setgroups(own)
        if bad:
            raise Stop("config 資料夾或設定檔可被 root 以外的帳號讀取，不可存放權杖與金鑰，請回報。")

    def verify(self) -> None:
        env = self.active()
        want = self.settings(env)
        if any(want.get(name) for name in PUBLISHING):
            self.root_only()
            print("  發布設定：已逐一以 NAS 各帳號實測，只有 root 可讀")
        if code_digest(self.code(env)) != want["LOTTO_CODE_DIGEST"]:
            raise Stop("程式碼與稽核摘要不符。")
        if self.python(env, "-c", PROBE).strip() != "ok":
            raise Stop("套件自我測試沒有通過。")
        print("  執行緒、numpy、pandas、cryptography：可用")
        taken = json.loads(self.cli(env, "snapshot", "--code-ref", want["LOTTO_CODE_SHA"]))
        try:
            self.cli(env, "verify", "--snapshot", taken["path"], "--expect", taken["sums_sha256"])
        except Stop as exc:  # a copy with a damaged daily file: only moving that file helps
            bad = sorted(set(re.findall(r"(?m)^daily/(draws_[LP])\.csv(?=: )", str(exc))))
            if not bad:
                raise
            moves = "；".join(f"sudo mv {self.root}/data/daily/{name}.csv {self.root}/data/{name}.bad"
                             for name in bad)
            raise Stop(f"{exc}\n每日資料檔損壞。請在 NAS 執行：{moves}，再重貼；"
                       "缺少的期別由年度檔補回。") from None
        self.cli(env, "restore", "--snapshot", taken["path"], "--expect", taken["sums_sha256"])
        rows = {}
        for game in ("L", "P"):
            table = self.root / "data" / "canonical" / f"draws_{game}.csv"
            rows[game] = len(table.read_text("utf-8").splitlines()) - 1
        print(f"  快照逐檔雜湊與還原演練：通過；大樂透 {rows['L']:,} 期、威力彩 {rows['P']:,} 期")
        self.cli(env, "due", ok=(nas_run.NOTHING_DUE, nas_run.RETRY_USEFUL, 5, nas_run.DAILY_USEFUL))
        status = json.loads(self.cli(env, "status", ok=(0, 1)))
        print(f"  status 可執行；待注意：{'、'.join(status['problems']) or '無'}")
        self.inspect(env)
        print("  更新服務：執行中、非 root、唯讀、無連接埠、只掛本資料夾")

    def inspect(self, env: Path) -> None:
        found = self.compose(env, "ps", "-q", "updater").split()
        if len(found) != 1:
            raise Stop("更新服務沒有在執行。")
        box = json.loads(self.run([self.docker, "inspect", found[0]]))[0]
        host, state = box["HostConfig"], box["State"]
        facts = {
            "執行中": state["Running"] and not state.get("Restarting") and not box["RestartCount"],
            "無連接埠": not host.get("PortBindings") and not any(
                (box["NetworkSettings"].get("Ports") or {}).values()),
            "非 root": box["Config"]["User"] == f"{ID}:{ID}",
            "非特權": not host["Privileged"] and host["ReadonlyRootfs"],
            "只掛本資料夾": all(m["Source"].startswith(f"{self.root}/") for m in box["Mounts"]
                          if m["Type"] != "tmpfs"),
        }
        bad = [name for name, good in facts.items() if not good]
        if bad:
            raise Stop(f"更新服務不符合：{'、'.join(bad)}")

    def rollback(self) -> None:
        if self.pending.exists():  # never switched: the version in use is the one to keep
            if self.config.exists():
                self.compose(self.config, "up", "-d", "--no-deps", "updater")
                text = f"使用中的版本 {self.code(self.config).name} 維持執行"
            else:
                self.compose(self.pending, "stop", "updater")
                text = "更新服務已停止"
            self.pending.unlink()
            print(f"上次安裝沒有完成切換：{text}，資料原封不動。")
            return
        env = self.active()
        if not self.previous.exists():
            self.compose(env, "stop", "updater")
            print("沒有前一版：更新服務已停止，資料原封不動。重新啟用請執行 install。")
            return
        shutil.copyfile(str(self.previous), str(self.pending))
        self.pending.chmod(0o600)
        self.switch(self.pending)
        self.verify()
        print(f"已回到前一版 {self.code(self.config).name}；資料原封不動。")

    # -- everything in one go (D-083) ----------------------------------------------
    def stage(self, name: str, work) -> None:
        print(f"== {name}", flush=True)
        self.facts["steps"][name] = "fail"
        try:
            self.facts["steps"][name] = work() or "ok"
        except (Stop, OSError):
            raise
        except Exception as exc:  # an answer that is no JSON or lacks a field: not verified
            raise Stop(f"回應不符預期（{type(exc).__name__}）") from exc

    def auto(self, drill: str = "") -> None:
        """The first failure ends it; the version in use then is a verified one, or none."""
        try:
            self.stage("check", self.ready)
            try:
                self.stage("upgrade", self.upgrade)
                if drill and self.facts["steps"]["upgrade"] == "ok":
                    self.stage("drill", self.back_and_forth)
            except (Stop, OSError) as exc:
                print(f"未通過：{exc}", flush=True)
                self.stage("rollback", self.go_back)
                raise Stop("升級沒有完成，已自動回到原版本並驗證通過；資料原封不動。") from None
            self.stage("publish", self.send_again)
            self.stage("collect", self.collect)
        finally:
            print(MARK + json.dumps(self.facts), flush=True)

    def ready(self) -> None:
        if nas_run.hands_off(datetime.now(timezone.utc)):
            raise Stop("現在是保留時段（19:15～20:15、00:15～04:30），不執行。")
        self.facts["old"] = self.facts["now"] = self.code(self.active()).name
        self.check()
        self.at_start = self.others()

    def upgrade(self) -> str:
        used = self.settings(self.config)
        if used["LOTTO_CODE_DIGEST"] == self.digest and not self.pending.exists():
            try:
                self.verify()
                return "skip"
            except Exception:  # an earlier run was cut off: repair before going back
                print("已是這一版但驗證未通過，重新安裝", flush=True)
        self.install()
        self.facts["now"] = self.code(self.config).name
        return "ok"

    def back_and_forth(self) -> None:
        self.rollback()
        self.install()
        self.unchanged(self.at_start)  # upgrade and drill; install sees only its own part

    def go_back(self) -> None:
        """To the version before this run. If that does not work either, nothing runs."""
        try:
            if self.pending.exists():  # never switched
                self.rollback()
            if self.settings(self.config)["LOTTO_CODE_DIGEST"] != self.digest:
                self.verify()
            elif self.previous.exists():
                self.rollback()  # verifies as well
            else:
                raise Stop("沒有前一版可以回復。")
            self.facts["now"] = self.code(self.config).name
        except Exception as exc:  # whatever it is: the version in use is not verified
            print(f"回復未通過：{type(exc).__name__} {exc}", flush=True)
            self.facts["service"] = "unknown"
            try:
                self.compose(self.config, "stop", "updater")
                self.facts["service"] = "stopped"
            except Exception:
                raise Stop("升級與自動回復都沒有完成，也無法確認更新服務已停止。資料原封不動；"
                           "請不要再重貼，並立即回報。") from None
            raise Stop("升級與自動回復都沒有完成：更新服務已停止，不再更新也不再發布。資料原封不動；"
                       "請不要再重貼，並立即回報。") from None

    def send_again(self) -> str:
        env = self.active()
        if not any(self.settings(env).get(name) for name in PUBLISHING):
            print("發布未啟用：不傳送", flush=True)
            return "off"
        done = json.loads(self.cli(env, "publish", "--github"))
        print(f"APP 設定用的 verify_key（不是秘密）：{done.get('verify_key', '')}", flush=True)
        return "skip" if "unchanged" in done else "ok"

    def collect(self) -> None:
        """Read only. Counts, dates, hashes, times and result words, never a draw."""
        status = json.loads(self.cli(self.active(), "status", ok=(0, 1)))
        games = {}
        for game, digest in status["observations_sha256"].items():
            table = (self.root / "data" / "canonical" / f"draws_{game}.csv").read_text("utf-8")
            rows = [line.split(",") for line in table.splitlines()]
            day = rows[0].index("draw_date")
            games[game] = {"rows": len(rows) - 1, "date": max(row[day] for row in rows[1:]),
                           "sha256": digest}
        self.facts.update(games=games, problems=status["problems"])
        self.facts["updates"] = recent_runs(self.root / "data" / "update_log.jsonl")
        last = outcome(status["daily"]) if status.get("daily") else None
        self.facts["daily"] = last and [*last[:2], last[3]]  # it is always the same site
        self.facts["held"] = {game: self.held(game) for game in ("L", "P")}
        task = self.task()
        self.facts["monitor"] = self.monitored(task)
        self.facts["watch"] = self.watched(task)

    def held(self, game: str) -> list | None:
        """The rows from the daily page: how many, the newest draw date, when it was read."""
        try:
            with (self.root / "data" / "daily" / f"draws_{game}.csv").open("rb") as handle:
                rows = [line.split(",") for line in handle.read(1 << 20).decode().splitlines()]
            day, read = rows[0].index("draw_date"), rows[0].index("retrieved_at")
            newest = max(rows[1:], key=lambda row: row[day])
            return [len(rows) - 1, newest[day], newest[read]]
        except (OSError, ValueError, IndexError):  # none yet, or damaged: `problems` says so
            return None

    def task(self) -> str:
        """What DSM tells about the monitor task, or a word saying why there is nothing. The
        form is not documented by DSM, so little is taken for granted here."""
        try:
            text = self.run([SCHEDULER, "--get"])
        except Stop:
            return "no_answer"
        found = re.search(rf"(?mi)^\s*(?:Task\s+)?Name\s*:\s*\W?{MONITOR}\W?\s*$", text)
        if not found:
            return "no_task"
        return re.split(r"(?mi)^\s*(?:Task\s+)?(?:ID|Name)\s*:", text[found.end():])[0]  # to the next

    @staticmethod
    def monitored(task: str) -> str | list:
        """[last run, exit code] of the task, each "bad_format" if it cannot be read."""
        if task in NO_TASK:
            return task
        at = re.search(r"(?mi)^\s*Last\s*Run\s*Time\s*:\s*\[?(.+?)\]?\s*$", task)
        end = re.search(r"(?mi)^\s*(?:Last\s*Run\s*)?(?:Status|Result|Exit\s*Code)\s*:\s*(.+?)\s*$", task)
        out = ["bad_format", "bad_format"]
        for form in ("%a %b %d %H:%M:%S %Y", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S",
                     "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M"):
            with contextlib.suppress(TypeError, ValueError):
                out[0] = datetime.strptime(at[1], form).strftime("%Y-%m-%dT%H:%M:%S")
        code = end and re.search(r"(?:^|\W)([0-9]{1,3})(?:\W|$)", end[1])
        if code:
            out[1] = int(code[1])
        elif end and re.fullmatch(r"\W?(?:Success|Normal)\W?", end[1], re.I):
            out[1] = 0
        return out

    def watched(self, task: str) -> list:
        """[whether the task runs WATCH, exit code of WATCH run now]; never a word of either."""
        words = r"\s+".join(map(re.escape, WATCH.split()))
        if re.search(rf"(?m)(?:^|[\[\"':])\s*{words}\s*(?:[\]\"']|$)", task.replace("\\/", "/")):
            same = "same"
        else:  # another command that can be read: a path or several words, not a coded value
            other = r"(?i)(?:Command|Cmd|Script)\w*[\"']?\s*:\s*[\[\"']*(?:/|\S+[ \t]+\S)"
            same = "other" if re.search(other, task) else "unread"
        try:
            told = json.loads(self.run(WATCH.split(), ok=(0, 1)))
            return [same, self.ended if isinstance(told["problems"], list) else "fail"]
        except (Stop, ValueError, KeyError, TypeError):
            return [same, "fail"]

    # -- publishing (D-068) ------------------------------------------------------
    def publish_with(self, values: dict[str, str], names: dict = PUBLISHING) -> None:
        """In every settings file, so that a rollback neither revives nor loses them."""
        env = self.active()
        guard_time()  # before the first change
        for file in (self.config, self.previous, self.pending):
            if file.exists():
                kept = {k: v for k, v in self.settings(file).items() if k not in names}
                self.save(file, {**kept, **values})
        self.compose(env, "up", "-d", "--no-deps", "updater")

    def publish_on(self) -> None:
        self.ask_and_keep(PUBLISHING)

    def deploy_on(self) -> None:
        """Closed until the signing key is separated (T-146, L-A00 8151967620)."""
        raise Stop("deploy-on 已停用：它會讓 NAS 把未加密的整理資料寫到第二個私人庫，"
                   "簽章分離啟用前不得啟用（T-146）。沒有變更任何設定。"
                   "曾經設定過部署庫的，請執行 publish-off 清除（發布設定會一併清除，之後重新 publish-on）。")

    def ask_and_keep(self, names: dict) -> None:
        self.active()
        if not sys.stdin.isatty():
            raise Stop("需要可輸入的連線：請用 ssh -t。")
        self.root_only()  # before anything secret is asked for
        values = {}
        for name, (label, form) in names.items():
            ask = input if name.endswith("REPO") else getpass.getpass
            print(f"{label}：", end="", flush=True)  # sudo may leave no locale to the prompt
            values[name] = typed(ask, "").strip()
            if not re.fullmatch(form, values[name]):
                raise Stop("格式不符，沒有變更任何設定：請重跑並重新貼上。")
        self.publish_with(values, names)
        try:
            self.root_only()
        except (Stop, OSError):
            self.publish_off()
            raise
        print("發布設定已存入（已實測只有 root 可讀），更新服務已用新設定重新啟動。")

    def publish_off(self) -> None:
        try:
            self.publish_with({}, {**PUBLISHING, **DEPLOYING})
        except (Stop, OSError) as exc:
            raise Stop("更新服務可能仍持有舊設定：請立即到 GitHub 刪除寫入權杖，再重跑 publish-off。"
                       f"\n原因：{exc}") from None
        print("發布設定已清除，此後不再傳送。GitHub 上的寫入權杖請一併刪除。")


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # sudo may leave no locale
    command, extra = (argv[0] if argv else ""), argv[1:]
    if not (command in ("verify", "rollback", "publish-on", "publish-off", "deploy-on") and not extra
            or command in ("check", "install") and len(extra) == 1 and re.fullmatch(r"[0-9a-f]{64}", extra[0])
            or command == "auto" and re.fullmatch(r"[0-9a-f]{64}( drill)?", " ".join(extra))):
        print(__doc__, file=sys.stderr)
        return 2
    source = Path(__file__).resolve().parents[2]
    nas = Nas(source.parents[1], source, *extra[:1])
    if command == "auto":
        sys.stdout = Deaf(sys.stdout)
    try:
        if os.geteuid() != 0:
            raise Stop("需要 root：請用 sudo 執行。")
        getattr(nas, command.replace("-", "_"))(*extra[1:])
    except (Stop, OSError) as exc:
        print(f"\n停止：{exc}", file=sys.stderr)
        return 1
    print("\n完成。", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

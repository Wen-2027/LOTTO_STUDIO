"""Check the protections on the Owner's real data, on the Owner's computer (T-59, D-089).

    py -3.12 -I -B scripts\\real_data_check.py --data-dir DIR --report FILE
        [--resume OLD_REPORT] [--expect-digest DIGEST] [--python PYTHON]

DIR is the --data-dir of scripts/data_cli.py. It is only read: the checks work on a
temporary copy of its data folders and records, deleted afterwards, and every file of DIR
is hashed before and after. No draw row or draw field is changed, not even in the copy.
Nothing is downloaded or uploaded (sockets are blocked in the checking processes), and no
key or token is read. The only import is of the stored yearly files into a throwaway copy.
Every check runs in its own process under its own time limit; all checks together end
within LIMIT_SECONDS.

The report holds, per check, its number, PASS / FAIL / SKIP / ERROR, how many cases ran,
fixed failure codes with counts and what the check cannot show. Nothing from the data can
pass: no period, date, drawn number, file content, path, user or host name, and of an
exception only its class name. It is rewritten after every check, so an interrupted run
can be continued with --resume: checks that passed are kept only if the code digest and
the data hash are unchanged, everything else runs again.

--expect-digest refuses to run unless DIGEST is the code digest of this tree (code_digest in
deploy/nas/nas_run.py, also printed as "code ..." by a run and kept in the report). It covers
the path and bytes of every .py file under src, scripts and deploy, tracked by git or not,
plus requirements.txt and deploy/nas/compose.yml. It does NOT cover streamlit_app.py, tools,
tests, files of other types under those folders (such as src .js), documents, the data, or
the Python and packages actually installed. Any change to a covered file, one in src too,
gives a new value: recompute it on a clean checkout of the commit to be audited (elsewhere
than Windows: python3), have that value audited, then pass it here:

    py -3.12 -I -B deploy\\nas\\nas_run.py --print-digest

Bytes are hashed as they are, so a checkout that converts line endings gives another value.

Needs numpy and pandas (the .venv of deploy/acceptance.md). Exit codes: 0 no FAIL or
ERROR, 1 otherwise, 2 could not start, 3 nothing was checked (no data).
Coverage of the pending register is partial: tests/pending_real_data/REAL_DATA_CHECK.md.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
for folder in (ROOT / "scripts", ROOT / "deploy" / "nas"):
    sys.path.append(str(folder))  # -I does not add them

from data_cli import check_data_dir  # noqa: E402  (same rule for folders in the repository)
from nas_run import code_digest  # noqa: E402
from lotto_studio.data.store import write_atomic  # noqa: E402

LIMIT_SECONDS = 28 * 60
BOTH = ("L", "P")
# (check, games, seconds): highest priority first, so that a short run loses the last ones
PLAN: tuple[tuple[str, tuple[str, ...], int], ...] = (
    ("D1", ("",), 60), ("D2", BOTH, 60), ("D3", BOTH, 60), ("D4", BOTH, 60),
    ("D5", BOTH, 90), ("D6", BOTH, 180), ("E1a", BOTH, 420), ("E1b", BOTH, 240),
    ("B1", BOTH, 360), ("G1", BOTH, 180), ("G2", BOTH, 120), ("B2", BOTH, 150),
    ("B3", BOTH, 150), ("B4", BOTH, 120), ("S1", BOTH, 90), ("S2", BOTH, 60),
    ("K1", ("",), 90),
)
# check -> (class of the auditor's grading, what it checks, what a PASS does not show)
ABOUT: dict[str, tuple[str, str, str]] = {
    "D1": ("A1", "原始檔雜湊與 manifest 相符", "只核對目前存檔；不證明下載時的來源內容"),
    "D2": ("A1", "儲存表的逐列雜湊（另一套計算）", "來源代號與取得時間不在雜湊內"),
    "D3": ("A1", "canonical 與隔離表由觀測表另行推導",
           "真實資料沒有衝突時，衝突隔離分支沒有被執行"),
    "D4": ("A1", "期別連續性、日期順序、缺期判定、連續區段",
           "核對缺期判定一致，不代表資料沒有缺期；首年起點之前的缺期無法得知"),
    "D5": ("A1", "年度檔另行解析後逐列比對觀測表", "只涵蓋資料目錄內的年度檔；不含每日結果頁"),
    "D6": ("A1", "同批年度檔在拋棄式副本重匯，列不增不減不改",
           "不含新年度檔或每日來源的首次匯入；衝突時不覆寫未驗"),
    "E1a": ("A3", "真實歷史上產生的票由本工具另行複核 14 項條件與零重疊",
            "抽樣期別與設定；加權分布、節點與時間上限分支未驗；沒有產生號碼的請求只計數"
            "（without_tickets）、不判失敗，PASS 不排除誤報無解"),
    "E1b": ("A3", "歷史相依條件（S06、S07、S13、S14）與聯合通過數，全組合比對",
            "抽樣兩個歷史切點、預設參數；不依歷史的單項通過數另由 A05 核證"),
    "B1": ("A2", "走步回測只讀過去：交給策略的資料、截掉後段", "抽樣期別；時間受限的期別不可比"),
    "G1": ("A4", "每一種可能的票券對真實開獎的獎級（兩套計算）",
           "每版獎級表抽首末兩期；獎級表本身以規格為準，未對官方文件"),
    "G2": ("A4", "真實開獎逐期對獎與介面對獎函式",
           "對獎票是真實開出的號碼，不是產品產出的票；不含獎金、加碼獎、頁面操作"),
    "B2": ("A2", "走步回測重跑結果一致、歷史雜湊", "僅同一台電腦、同一版本"),
    "B3": ("A4", "走步回測的命中、獎級、分期接線（另行計算）",
           "隨機票與少量引擎票；缺特別號的期別只在真實資料有缺值時涵蓋"),
    "B4": ("B", "精確隨機基準的期望、變異、尾端與接線",
           "只比對前兩階動差與檢定接線，不逐點比對分布"),
    "S1": ("B", "第一區統計另行計算逐值比對", "不含畫面呈現"),
    "S2": ("B", "特別號／第二區統計另行計算逐值比對", "不含畫面呈現"),
    "K1": ("A1", "真實資料快照可驗證、還原；紀錄副本改一位元組即發現",
           "暫存目錄內演練；未改開獎檔；不是 NAS 或備份媒體實機"),
}
# engine (#140) and baseline (#150) changed after the real-data runs of 2026-12-25
RECHECK = ("E1a", "E1b", "B1", "B2", "B3", "B4")
# what this tool does not check; listed in every report so that it is never read as checked
NOT_CHECKED: tuple[tuple[str, str, str], ...] = (
    ("D7", "A1", "儲存列被改即拒絕：改開獎列即虛構資料，需靜態核證"),
    ("D8", "A1", "壞列整檔拒絕、不寫入：改開獎列即虛構資料，需靜態核證"),
    ("D9", "A1", "衝突隔離、不覆寫歷史：改開獎列即虛構資料，需靜態核證或不變量證明"),
    ("B5", "A4", "缺特別號不補值：清空欄位即虛構資料，需靜態核證"),
    ("X1", "A5", "權限、權杖、加密傳輸、簽章、撤權、防回放："
                 "需實際簽發權杖、私人庫與雲端；本工具不讀金鑰、不連網"),
    ("X2", "A7", "來源抓取、robots、拒絕停讀、節奏與排程：需實際取得的回應與實機紀錄"),
    ("X3", "A6", "NAS 安裝、升級、回退、DSM 監看、不影響其他專案：需 NAS 實機"),
    ("X4", "各類", "正式部署的頁面行為與手動操作：需正式部署與人工核對"),
    ("X5", "A3", "不依歷史條件的全樣本空間窮舉：另由 A05 核證"),
    ("X6", "各類", "上限、鎖讓渡、併發、記憶體與失敗分支：需改常數或注入例外，不符 D-089"),
)
STATUSES = ("PASS", "FAIL", "SKIP", "ERROR")
REASONS = frozenset({"no_data", "no_raw", "no_archive", "insufficient_history", "no_cases",
                     "time_limit", "no_result", "not_run", "files_rejected"})
CODE = re.compile(r"[a-z][a-z0-9_]{0,39}")
ERROR_NAME = re.compile(r"[A-Za-z_]{1,60}")
HEX = re.compile(r"[0-9a-f]{64}")
MARK = "@@RESULT "
# all that is copied and hashed: these folders and the *.jsonl records beside them
TREES = ("raw", "observations", "canonical", "quarantine", "daily")


def block_network() -> None:
    """Nothing here needs the network; any attempt is an error."""
    import socket

    def refused(*args: object, **kwargs: object) -> None:
        raise OSError("network is blocked during the real-data check")

    socket.socket.connect = refused  # type: ignore[method-assign]
    socket.socket.connect_ex = refused  # type: ignore[method-assign]
    socket.create_connection = socket.getaddrinfo = refused  # type: ignore[assignment]


def worker(check: str, game: str, data: Path, work: Path, seconds: float) -> int:
    """One check in this process. The only output read is the result line."""
    block_network()
    try:
        import real_data_checks

        result = real_data_checks.run(check, game, data, work, seconds)
    except BaseException as exc:  # boundary: only the class name leaves
        result = {"status": "ERROR", "error": type(exc).__name__}
    print("\n" + MARK + json.dumps(result), flush=True)
    return 0


def _numbers(value: object) -> dict[str, int]:
    if not isinstance(value, dict):
        return {}
    return {k: v for k, v in value.items() if isinstance(k, str) and CODE.fullmatch(k)
            and type(v) is int and 0 <= v < 10**10}


def sanitise(raw: object) -> dict[str, object]:
    """Keep only a status, a fixed reason, a class name and counts under fixed codes."""
    if not isinstance(raw, dict) or raw.get("status") not in STATUSES:
        return {"status": "ERROR", "reason": "no_result", "executed": 0, "failures": {},
                "counts": {}}
    executed = raw.get("executed")
    out: dict[str, object] = {
        "status": raw["status"],
        "executed": executed if type(executed) is int and 0 <= executed < 10**10 else 0,
        "failures": _numbers(raw.get("failures")), "counts": _numbers(raw.get("counts"))}
    if raw.get("reason") in REASONS:
        out["reason"] = raw["reason"]
    if isinstance(raw.get("error"), str) and ERROR_NAME.fullmatch(raw["error"]):
        out["error"] = raw["error"]
    return out


def run_check(python: str, check: str, game: str, data: Path, work: Path,
              seconds: float) -> dict[str, object]:
    command = [python, "-I", "-B", str(Path(__file__).resolve()), "--worker", check,
               "--game", game, "--data-dir", str(data), "--work", str(work),
               "--seconds", str(seconds)]
    try:  # output is captured: a library warning or traceback could quote a value
        done = subprocess.run(command, capture_output=True, timeout=seconds, check=False)
    except subprocess.TimeoutExpired:
        return sanitise({"status": "ERROR", "reason": "time_limit"})
    lines = [line for line in done.stdout.decode("ascii", "replace").splitlines()
             if line.startswith(MARK)]
    try:
        return sanitise(json.loads(lines[-1][len(MARK):]))
    except (IndexError, ValueError):
        return sanitise(None)


def hashes(data: Path) -> dict[str, str]:
    out = {}
    for path in sorted(data.rglob("*")):
        if path.is_file() and path.name != ".lock":  # held by a writer: unreadable on Windows
            digest = hashlib.sha256()
            with path.open("rb") as handle:
                while chunk := handle.read(1 << 20):
                    digest.update(chunk)
            out[path.relative_to(data).as_posix()] = digest.hexdigest()
    return out


def checked(name: str) -> bool:
    """Whether a file of the data folder (relative, "/" separated) is checked."""
    first, inside, _ = name.partition("/")
    return ((first in TREES if inside else first.endswith(".jsonl"))
            and not name.rsplit("/", 1)[-1].startswith(".tmp-"))


def data_hash(files: dict[str, str]) -> str:
    """One hash of the files that are checked."""
    text = "".join(f"{digest}  {name}\n" for name, digest in sorted(files.items())
                   if checked(name))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def copy_checked(data: Path, target: Path, files: dict[str, str]) -> None:
    for name in files:
        if checked(name):
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(data / name, target / name)


def remove(folder: Path) -> bool:
    def writable(function, path, _exc) -> None:  # type: ignore[no-untyped-def]
        try:
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            function(path)
        except OSError:
            pass

    handler = {"onexc" if sys.version_info >= (3, 12) else "onerror": writable}
    shutil.rmtree(folder, **handler)  # type: ignore[call-overload]
    return not folder.exists()


def has_packages(python: str) -> bool:
    try:
        return subprocess.run([python, "-I", "-c", "import numpy, pandas; numpy.bitwise_count"],
                              capture_output=True, timeout=120).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def find_python(given: str | None) -> str | None:
    """This Python if it has the packages, else a virtual environment set up earlier."""
    inside = ("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")
    candidates = [given] if given else [sys.executable, str(ROOT.joinpath(".venv", *inside))]
    if os.name == "nt" and not given:  # made by the restore block of deploy/nas/README.md
        candidates.append(r"C:\ls-nas\restore-venv\Scripts\python.exe")
    return next((c for c in candidates if c and has_packages(c)), None)


def preflight(data: Path, report: Path) -> tuple[Path, Path]:
    data, report = check_data_dir(data), check_data_dir(report)
    if not data.is_dir() or not ((data / "observations").is_dir()
                                 or (data / "manifest.jsonl").is_file()):
        raise ValueError("--data-dir must be the data folder of data_cli.py")
    if report.is_relative_to(data):
        raise ValueError("--report must be outside the data folder, which is only read")
    if report.is_dir():
        raise ValueError("--report must be a file name")
    return data, report


def carried(previous: Path | None, digest: str, content: str
            ) -> tuple[dict[tuple[str, str], dict[str, object]], str]:
    """(passed results of an earlier report that still hold, what happened)."""
    if previous is None:
        return {}, "not_requested"
    try:
        old = json.loads(previous.read_text("utf-8"))
        if old["code_digest"] != digest:
            return {}, "refused_code_changed"
        if old["data_hash"] != content:
            return {}, "refused_data_changed"
        kept = {}
        for entry in old["checks"]:
            if entry["status"] == "PASS" and entry["id"] in ABOUT and entry["game"] in (
                    "", "L", "P"):
                seconds = entry.get("seconds")
                kept[entry["id"], entry["game"]] = sanitise(entry) | {
                    "seconds": seconds if type(seconds) is int else 0, "carried": True}
    except (OSError, ValueError, KeyError, TypeError):
        return {}, "refused_unreadable"
    return kept, "accepted"


def entry_of(check: str, game: str, result: dict[str, object]) -> dict[str, object]:
    verdict = {"PASS": "PASS", "FAIL": "FAIL"}.get(str(result["status"]), "未驗")
    grade, title, limit = ABOUT[check]
    return {"id": check, "game": game, "class": grade, "title": title, "verdict": verdict,
            **result, "recheck_after_engine_change": check in RECHECK,
            "limit_of_evidence": limit}


def write_report(path: Path, body: dict[str, object],
                 done: dict[tuple[str, str], dict[str, object]]) -> dict[str, int]:
    """Every planned check is listed, run or not."""
    checks = [entry_of(check, game, done.get((check, game)) or sanitise(
        {"status": "SKIP", "reason": "not_run"}))
        for check, games, _ in PLAN for game in games]
    summary = {v: sum(c["verdict"] == v for c in checks) for v in ("PASS", "FAIL", "未驗")}
    text = json.dumps(body | {"summary": summary, "checks": checks, "not_checked": [
        {"id": name, "class": grade, "verdict": "未驗", "reason": why}
        for name, grade, why in NOT_CHECKED]},
        ensure_ascii=False, indent=2)
    write_atomic(path, (text + "\n").encode("utf-8"))
    return summary


def check_all(python: str, data: Path, files: dict[str, str], report: Path,
              body: dict[str, object], done: dict[tuple[str, str], dict[str, object]]) -> bool:
    """Run what is not in ``done``; True if the temporary copy is gone afterwards."""
    work = Path(tempfile.mkdtemp(prefix="lotto-realcheck-"))
    try:
        copy_checked(data, work / "data", files)
        deadline = time.monotonic() + LIMIT_SECONDS
        for check, games, seconds in PLAN:
            for game in games:
                if (check, game) not in done:
                    started = time.monotonic()
                    left = min(seconds, deadline - started)
                    if left < 1:
                        result = sanitise({"status": "SKIP", "reason": "time_limit"})
                    else:
                        scratch = Path(tempfile.mkdtemp(dir=work, prefix="w-"))
                        result = run_check(python, check, game, work / "data", scratch, left)
                        remove(scratch)
                    done[check, game] = result | {
                        "seconds": round(time.monotonic() - started), "carried": False}
                    with contextlib.suppress(OSError):  # the last write reports it
                        write_report(report, body, done)
                result = done[check, game]
                why = result.get("error") or result.get("reason") or " ".join(
                    f"{k}={v}" for k, v in result["failures"].items())
                print(f"{check:4} {game or '-'}  {result['status']:5} "
                      f"{'(kept) ' if result['carried'] else ''}{why}", flush=True)
    finally:
        removed = remove(work)
        if not removed:
            print("WARNING: delete the folder lotto-realcheck-* in the temporary folder",
                  file=sys.stderr)
    return removed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--resume", type=Path, help="earlier report: keep what still passes")
    parser.add_argument("--expect-digest", help="run only if this is the code digest of this tree (see above)")
    parser.add_argument("--python", help="a Python with numpy and pandas, if this one has none")
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    parser.add_argument("--game", default="", help=argparse.SUPPRESS)
    parser.add_argument("--work", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--seconds", type=float, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.worker:
        return worker(args.worker, args.game, args.data_dir, args.work, args.seconds)
    for stream in (sys.stdout, sys.stderr):  # a Windows console may not be UTF-8
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    if not args.report:
        parser.error("--report is required")
    try:
        data, report = preflight(args.data_dir, args.report)
        digest = code_digest(ROOT)
        if args.expect_digest and args.expect_digest != digest:
            raise ValueError("this code is not the audited version (digest differs)")
        python = find_python(args.python)
        if python is None:
            raise ValueError("no Python with numpy and pandas: run this with the .venv of "
                             "deploy/acceptance.md, or give --python")
        before = hashes(data)
        content = data_hash(before)
        done, resume = carried(args.resume, digest, content)
        started = time.monotonic()
        body: dict[str, object] = {
            "report": "lotto_studio_real_data_check", "version": 1,
            "contains_draw_data": False, "complete": False,
            "coverage": "partial: tests/pending_real_data/REAL_DATA_CHECK.md",
            "code_digest": digest, "data_hash": content, "resume": resume,
            "tool": {"python": platform.python_version(), "system": platform.system()},
            "limit_seconds": LIMIT_SECONDS,
            "draw_rows_changed": False,
        }
        print(f"code {digest}\ndata {content}\nresume {resume}", flush=True)
        write_report(report, body, done)
        removed = check_all(python, data, before, report, body, done)
        unchanged = hashes(data) == before
        body |= {"complete": True, "source_unchanged": unchanged, "work_copy_removed": removed,
                 "elapsed_seconds": round(time.monotonic() - started)}
        summary = write_report(report, body, done)
    except ValueError as exc:  # our own messages, raised before any check
        print(f"FAILED: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:  # its text could hold a path
        print(f"FAILED: {type(exc).__name__}", file=sys.stderr)
        return 2
    print(" ".join(f"{k}={v}" for k, v in summary.items())
          + f" source_unchanged={unchanged} work_copy_removed={removed}; report written")
    statuses = {r["status"] for r in done.values()}
    if statuses & {"FAIL", "ERROR"} or not (unchanged and removed):
        return 1
    return 0 if "PASS" in statuses else 3


if __name__ == "__main__":
    sys.exit(main())

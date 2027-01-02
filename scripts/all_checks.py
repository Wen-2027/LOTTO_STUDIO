"""在擁有者電腦上一次跑完各本機核對工具，印出可直接貼回的彙總（T-140）。

    .venv\\Scripts\\python -I -B scripts\\all_checks.py --data-dir DIR

請用 deploy/acceptance.md 的 .venv。DIR 是 scripts/data_cli.py 的 --data-dir；各工具只讀
不寫、不連網。依序執行 expectation_check、indicator_check、research_check（不含 --slow，
S13 未核對）、backtest_full --self-check 30、long_run_check、rating_timing、timing_check；可能
要數小時。timing_check 只量耗時與記憶體峰值（T-50、T-182），它記「通過」只表示兩彩種都
量到，不判定 T-50。
某一項需要更多參數或要看完整輸出時，直接執行該工具。

兩個彩種都有資料時，最後核對「缺彩種」的處理（T-144、T-145）：把其中一個彩種（檔案較小
者）的真實資料檔複製到系統暫存資料夾（不含另一彩種，結束即刪除；原資料目錄不動），七項
工具在其上各跑一次，都必須回 3 並寫「未全部核對」。為省時間，backtest_full 只跑 1 期、
long_run_check 只用隨機對照跑 2 期分 2 批、rating_timing 不量 S13、timing_check 每種 1 次。
research_check 沿用第一次的結果；indicator_check 與 rating_timing 需重算該彩種。
這項核對遇到讀寫錯誤時記「無法判定」，只印錯誤種類，不印路徑，仍照常總結。

只需要這一項時加 --missing-game-only：不跑上列七項工具，也不核對兩彩種皆缺，只做上一段的
核對（research_check 沒有第一次的結果可沿用，會對留下的彩種重算；不含 S13）。兩個彩種的
資料檔不齊時記「沒有資料」，結束碼 3。不存進度，中斷後再執行是從頭做。

彙總只含各工具本來就只印彙總的那些行（通過與否、期數、批數、耗時、記憶體峰值），不含期別、日期或
號碼；子程序的錯誤訊息一律不轉印。請把「核對彙總」起的全部文字貼回。
結束碼：0 全部通過；1 有不符；2 有工具無法執行；3 沒有資料，或任一彩種沒有資料（未全部
核對，即使該工具本身回 0 也不記通過）；4 有工具未完成或無法判定。
本次的暫存資料夾（名稱以 lotto-check- 開頭，可能含資料檔副本）未能刪除或無法確認已刪除時，
印出該資料夾名稱且總結不記通過：各工具結果照列，有不符或無法執行時仍回 1 或 2，否則回 4。
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))  # -I does not add it

from research_check import code_digest  # noqa: E402

from lotto_studio.domain.games import GAMES  # noqa: E402

# (script, further arguments, lines of it to keep)
BRIEF = r"FAIL|無法|沒有|^總結"  # many PASS lines: counted, not repeated
SHORT = r"^[LP][ :]|^總結|^沒有|^中斷|^拒絕|^無法|^已中斷"
TIMING = SHORT + r"|^處理器|^行程記憶體|^未全部"
TOOLS = (("expectation_check", (), BRIEF),
         ("indicator_check", (), BRIEF),
         ("research_check", (), BRIEF),
         ("backtest_full", ("--self-check", "30"), SHORT),
         ("long_run_check", (), SHORT),
         ("rating_timing", (), SHORT),
         ("timing_check", (), TIMING))
# run once more with one game's file only
ONE_GAME = (("expectation_check", ()), ("indicator_check", ()), ("research_check", ()),
            ("backtest_full", ("--self-check", "1")),
            ("long_run_check", ("--periods", "2", "--batch", "1", "--strategy", "random")),
            ("rating_timing", ("--s13-periods", "0")),
            ("timing_check", ("--runs", "1")))
MEANING = {0: "通過", 1: "有不符", 2: "無法執行", 3: "沒有資料", 4: "未完成或無法判定"}


def execute(name: str, data_dir: Path, extra: tuple[str, ...]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-I", "-B", str(ROOT / "scripts" / f"{name}.py"),
         "--data-dir", str(data_dir), *extra],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)  # a traceback could quote a row


def run_tool(name: str, extra: tuple[str, ...], keep: str, data_dir: Path,
             unlisted: tuple[str, ...] = ()) -> tuple[int, bool]:
    """Prints this tool's part; returns its code and whether only some games had data.
    ``unlisted`` arguments are passed on but not printed (they name temporary files)."""
    started = time.monotonic()
    done = execute(name, data_dir, extra + unlisted)
    lines = done.stdout.decode("utf-8", "replace").splitlines()
    code = done.returncode if done.returncode in MEANING else 2
    # an uncaught error also exits 1: without a reported disagreement it is not one
    if code == 1 and not any(re.search(r"FAIL|不一致|：不符|有不符", line) for line in lines):
        code = 2
    # some tools exit 0 after comparing one game only: that is not a pass
    without = sum(bool(re.match(r"[LP]: 沒有", line)) for line in lines)
    partial = 0 < without < len(GAMES)
    if partial and code == 0:
        code = 3
    meaning = MEANING[code]
    if partial:
        meaning = "未全部核對" if code == 3 else f"{meaning}；未全部核對"
    passed, failed = (sum(f": {word}" in line for line in lines) for word in ("PASS", "FAIL"))
    counts = f"；PASS {passed}、FAIL {failed}" if passed or failed else ""
    print(f"{' '.join((name, *extra))}：{meaning}（結束碼 {done.returncode}，"
          f"{time.monotonic() - started:.0f} 秒）{counts}", flush=True)
    for line in lines:
        if re.search(keep, line):
            print(f"  {line}", flush=True)
    return code, partial


def one_game(kept: str, code: int, lines: list[str]) -> int:
    """What a tool did with ``kept`` as the only game with data: 0 it says the other one was
    not checked, 1 it reads as a full pass or names the wrong game, 4 cannot be told."""
    said = "\n".join(lines)
    if code == 0 or "全部相符" in said:
        return 1
    if code != 3:
        return 4
    named = [game for game in GAMES if re.search(rf"(?m)^{game}: 沒有", said)]
    return 0 if "未全部核對" in said and named == [g for g in GAMES if g != kept] else 1


def missing_game(data_dir: Path, folder: Path, unlisted: dict[str, tuple[str, ...]]) -> int:
    """Each tool of ONE_GAME on a copy that holds one game's real file only (T-144, T-145)."""
    files = {game: data_dir / "observations" / f"draws_{game}.csv" for game in GAMES}
    kept = min(files, key=lambda game: files[game].stat().st_size)
    copy = folder / "one"
    (copy / "observations").mkdir(parents=True)
    shutil.copyfile(files[kept], copy / "observations" / files[kept].name)
    print(f"缺彩種處理：只複製 {kept} 的資料檔到系統暫存資料夾核對，結束即刪除", flush=True)
    found = []
    for name, extra in ONE_GAME:
        started = time.monotonic()
        done = execute(name, copy, extra + unlisted.get(name, ()))
        found.append(one_game(kept, done.returncode,
                              done.stdout.decode("utf-8", "replace").splitlines()))
        word = {0: "PASS", 1: "FAIL"}.get(found[-1], "無法判定")
        print(f"  缺彩種 {name}: {word}（結束碼 {done.returncode}，"
              f"{time.monotonic() - started:.0f} 秒）", flush=True)
    return 1 if 1 in found else 4 if 4 in found else 0


def missing_game_or_unknown(data_dir: Path, folder: Path,
                            unlisted: dict[str, tuple[str, ...]]) -> int:
    """missing_game; a file system error is 4 (cannot be told), so the summary still comes."""
    try:
        return missing_game(data_dir, folder, unlisted)
    except OSError as exc:  # its message names paths: the kind only
        print(f"缺彩種處理：無法判定（{type(exc).__name__}）", flush=True)
        return 4


def leftover(folder: Path) -> str:
    """What to say about this run's temporary folder; "" only if it is known to be gone."""
    try:
        os.lstat(folder)  # Path.exists() can answer False when it cannot tell
    except FileNotFoundError:
        return ""
    except OSError as exc:  # its message names paths: the kind only
        return f"無法確認暫存資料夾是否已刪除（{type(exc).__name__}）"
    return "暫存資料夾未能刪除"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="一次跑完各本機核對工具並彙總。")
    parser.add_argument("--data-dir", type=Path, required=True,
                        help="data_cli.py 的資料目錄（只讀）")
    parser.add_argument("--missing-game-only", action="store_true",
                        help="只核對缺彩種的處理，不跑其他工具")
    args = parser.parse_args(argv)
    tools = () if args.missing_game_only else TOOLS
    data_dir = args.data_dir.resolve()
    print(f"核對彙總（程式指紋 {code_digest()[:12]}）", flush=True)
    codes, partial, folder, left = [], False, None, ""
    planned = len(tools) + 1  # the last one: missing_game
    try:
        # Not TemporaryDirectory: on Python 3.12 its cleanup raises PermissionError (a locked
        # file on Windows) even with ignore_cleanup_errors, in a traceback naming paths.
        folder = Path(tempfile.mkdtemp(prefix="lotto-check-"))
        # the second run of research_check reuses what the first one worked out
        unlisted = {"research_check": ("--state", str(folder / "research.json"))}
        for number, (name, extra, keep) in enumerate(tools, 1):
            print(f"[{number}/{planned}] 執行 {name}……", file=sys.stderr, flush=True)
            code, some = run_tool(name, extra, keep, data_dir, unlisted.get(name, ()))
            codes.append(code)
            partial = partial or some
        both = all((data_dir / "observations" / f"draws_{game}.csv").is_file()
                   for game in GAMES)
        if both and not partial and 3 not in codes:
            print(f"[{planned}/{planned}] 缺彩種處理……", file=sys.stderr, flush=True)
            codes.append(missing_game_or_unknown(data_dir, folder, unlisted))
        else:
            print("缺彩種處理：未核對（兩個彩種都有資料時才核對）", flush=True)
            if not tools:  # nothing else ran: an empty list of results must not pass
                codes.append(3)
    except KeyboardInterrupt:
        print(f"中斷：只完成 {len(codes)}/{planned} 項，不是通過", flush=True)
        return 1 if 1 in codes else 4
    finally:
        if folder is not None:
            shutil.rmtree(folder, ignore_errors=True)  # only the folder of this run; never raises
            left = leftover(folder)
        if left:  # the name only: the path would name the account
            print(f"{left}：系統暫存資料夾下的 {folder.name}，其中可能有資料檔副本。"
                  "只處理名稱完全相同的這一個；無法確認就不要刪", flush=True)
    # a folder that may still hold a copy is never a pass; a disagreement still comes first
    worst = next((code for code in (1, 2, 4, 3) if code in codes or (left and code == 4)), 0)
    meaning = MEANING[worst]
    if partial or (worst == 3 and codes.count(3) < len(codes)):
        meaning = "未全部核對" if worst == 3 else f"{meaning}；未全部核對"
    if left:
        meaning += "；暫存未確認清除"
    print(f"總結：{len(codes)} 項，通過 {codes.count(0)} 項；{meaning}", flush=True)
    return worst


if __name__ == "__main__":
    raise SystemExit(main())

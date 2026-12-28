"""在擁有者電腦上一次跑完各本機核對工具，印出可直接貼回的彙總（T-140）。

    .venv\\Scripts\\python -I -B scripts\\all_checks.py --data-dir DIR

請用 deploy/acceptance.md 的 .venv。DIR 是 scripts/data_cli.py 的 --data-dir；各工具只讀
不寫、不連網。依序執行 indicator_check、research_check（不含 --slow，S13 未核對）、
backtest_full --self-check 30、long_run_check、rating_timing；可能要數小時。某一項需要
更多參數或要看完整輸出時，直接執行該工具。

彙總只含各工具本來就只印彙總的那些行（通過與否、期數、批數、耗時），不含期別、日期或
號碼；子程序的錯誤訊息一律不轉印。請把「核對彙總」起的全部文字貼回。
結束碼：0 全部通過；1 有不符；2 有工具無法執行；3 沒有資料，或任一彩種沒有資料（未全部
核對，即使該工具本身回 0 也不記通過）；4 有工具未完成或無法判定。
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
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
TOOLS = (("indicator_check", (), BRIEF),
         ("research_check", (), BRIEF),
         ("backtest_full", ("--self-check", "30"), SHORT),
         ("long_run_check", (), SHORT),
         ("rating_timing", (), SHORT))
MEANING = {0: "通過", 1: "有不符", 2: "無法執行", 3: "沒有資料", 4: "未完成或無法判定"}


def run_tool(name: str, extra: tuple[str, ...], keep: str, data_dir: Path) -> tuple[int, bool]:
    """Prints this tool's part; returns its code and whether only some games had data."""
    started = time.monotonic()
    done = subprocess.run(
        [sys.executable, "-X", "utf8", "-I", "-B", str(ROOT / "scripts" / f"{name}.py"),
         "--data-dir", str(data_dir), *extra],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)  # a traceback could quote a row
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="一次跑完各本機核對工具並彙總。")
    parser.add_argument("--data-dir", type=Path, required=True,
                        help="data_cli.py 的資料目錄（只讀）")
    args = parser.parse_args(argv)
    data_dir = args.data_dir.resolve()
    print(f"核對彙總（程式指紋 {code_digest()[:12]}）", flush=True)
    codes, partial = [], False
    try:
        for number, (name, extra, keep) in enumerate(TOOLS, 1):
            print(f"[{number}/{len(TOOLS)}] 執行 {name}……", file=sys.stderr, flush=True)
            code, some = run_tool(name, extra, keep, data_dir)
            codes.append(code)
            partial = partial or some
    except KeyboardInterrupt:
        print(f"中斷：只完成 {len(codes)}/{len(TOOLS)} 項，不是通過", flush=True)
        return 1 if 1 in codes else 4
    worst = next((code for code in (1, 2, 4, 3) if code in codes), 0)
    meaning = MEANING[worst]
    if partial or (worst == 3 and codes.count(3) < len(codes)):
        meaning = "未全部核對" if worst == 3 else f"{meaning}；未全部核對"
    print(f"總結：{len(codes)} 項，通過 {codes.count(0)} 項；{meaning}", flush=True)
    return worst


if __name__ == "__main__":
    raise SystemExit(main())

"""在擁有者電腦上，量 14 項條件評級在本機真實開獎資料上的耗時（T-137）。

    .venv\\Scripts\\python -I -B scripts\\rating_timing.py --data-dir DIR

請用 deploy/acceptance.md 的 .venv。DIR 是 scripts/data_cli.py 的 --data-dir，只讀不寫，
不連網。每個彩種量三段：固定占比計數（每個程序只做一次）、S13 以外 13 項在全部已驗證
區段的評級（「策略回測」研究區的條件歷史評級用同一套計算）、最新已驗證連續區段的 S13。
S13 每期都要列舉全部組合，預設只量最後 --s13-periods 期；設成大於該段期數即量整段
（很久），0 為不量。

只印耗時與期數，不印評級、期別、日期或號碼；例外只印類別名稱。耗時只代表這台電腦。
結束碼：0 兩彩種都量完；2 無法執行；3 任一彩種沒有資料（量到的照印，但未全部核對）；
4 Ctrl+C。
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))  # -I does not add it

from research_check import segments, ticker  # noqa: E402  (same reading of the data)

from lotto_studio.backtest import condition_ratio  # noqa: E402
from lotto_studio.domain.conditions import CONDITION_IDS  # noqa: E402
from lotto_studio.domain.games import GAMES  # noqa: E402
from lotto_studio.domain.models import Draw  # noqa: E402


def measure(game: str, parts: list[list[Draw]], s13: int) -> None:
    ids = tuple(c for c in CONDITION_IDS if c != "S13")
    started = time.perf_counter()
    condition_ratio._fixed(game)  # cached, so timed apart (as research_check does)
    fixed = time.perf_counter() - started
    print(f"{game} 固定占比計數（一次性）：{fixed:.2f} 秒", flush=True)

    started = time.perf_counter()
    running, _ = condition_ratio.go_on(game, parts, ids)
    for test in running.values():
        test.finding()
    rest = time.perf_counter() - started
    print(f"{game} {len(ids)} 項評級（不含 S13）：{sum(map(len, parts))} 期，{rest:.2f} 秒",
          flush=True)

    part = parts[-1]
    count = min(s13, len(part))
    if not count:
        print(f"{game} S13：未量", flush=True)
        return
    first = len(part) - count
    tick = ticker(f"{game} S13", count)
    started = time.perf_counter()
    condition_ratio.observe(game, part, ("S13",), lambda t: tick(t - first), first)
    slow = time.perf_counter() - started
    whole = (f"整段；14 項合計 {fixed + rest + slow:.2f} 秒" if count == len(part)
             else "只量最後幾期，不是整段")
    print(f"{game} S13：{count} 期，{slow:.2f} 秒，每期 {slow / count:.2f} 秒（{whole}）",
          flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="量 14 項條件評級的耗時。")
    parser.add_argument("--data-dir", type=Path, required=True,
                        help="data_cli.py 的資料目錄（只讀）")
    parser.add_argument("--s13-periods", type=int, default=5,
                        help="S13 量最後幾期（預設 5；0 不量）")
    args = parser.parse_args(argv)
    if args.s13_periods < 0:
        parser.error("--s13-periods 不可為負")
    without, game = [], ""
    try:
        for game in GAMES:
            path = args.data_dir / "observations" / f"draws_{game}.csv"
            # a header alone is no data, not a failure to run
            found = (segments(path) if path.is_file()
                     and len(path.read_bytes().splitlines()) > 1 else [])
            if not found:
                print(f"{game}: 沒有資料檔或已驗證的連續區段", flush=True)
                without.append(game)
                continue
            measure(game, found, args.s13_periods)
    except KeyboardInterrupt:
        print("中斷：未完成", flush=True)
        return 4
    except Exception as exc:  # a message or a traceback could quote a row: the kind only
        print(f"{game}: 無法量測（{type(exc).__name__}）", flush=True)
        return 2
    if 0 < len(without) < len(GAMES):
        print(f"總結：未全部核對（{'、'.join(without)} 沒有資料，未量）", flush=True)
    return 3 if without else 0


if __name__ == "__main__":
    raise SystemExit(main())

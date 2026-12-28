"""在擁有者電腦上，用本機真實開獎資料核對「長回測分批」與「單次回測」結果是否相同（T-135）。

    .venv\\Scripts\\python -I -B scripts\\long_run_check.py --data-dir DIR

請用 deploy/acceptance.md 的 .venv。DIR 是 scripts/data_cli.py 的 --data-dir，只讀不寫，
不連網。每個彩種取最新已驗證連續區段的最後 --periods 期：一邊用同一個策略物件一次走完，
一邊用「策略回測」頁長回測的分批累積（backtest.resumable 的 LongRun、run_batch），每批換
一個新的策略物件（頁面每按一次也是如此），再逐期比較整筆結果與引擎狀態計數。
沒有經過網頁畫面；資料只用年度檔匯入的觀測表，不含每日結果頁的列。

只印相符或不符與期數、批數，不印期別、日期、號碼或逐期結果；例外只印類別名稱。
結束碼：0 兩彩種都相符；1 不符；2 無法執行；3 任一彩種沒有資料（已核對的照印，但未全部
核對，不是通過）；4 無法判定（不同的期達引擎時間或精修上限，不可重現）或 Ctrl+C。引擎每期約需數秒，每期要算兩次。
"""
from __future__ import annotations

import argparse
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))  # -I does not add it

from backtest_full import STRATEGIES, make_strategy  # noqa: E402  (the page's defaults)
from research_check import segments, ticker  # noqa: E402  (same reading of the data)

from lotto_studio.backtest import resumable, walk_forward  # noqa: E402
from lotto_studio.domain.games import GAMES  # noqa: E402
from lotto_studio.domain.models import Draw, history_hash  # noqa: E402
from lotto_studio.ui.limits import DEFAULT_TICKETS  # noqa: E402

SEED = 1  # the page's preset


def compare(game: str, part: list[Draw], name: str, periods: int, batch: int) -> int:
    """One line for the game; returns its exit code."""
    stop = len(part)
    warmup = max(stop - periods, 0)
    total = stop - warmup
    if total <= batch:
        print(f"{game}: 最新區段只有 {total} 期可判定，不足以分成兩批", flush=True)
        return 2
    whole = make_strategy(name, game, DEFAULT_TICKETS, SEED)
    one = walk_forward(game, part, whole, warmup=warmup, stop=stop)

    settings = getattr(whole, "settings", {"game": game, "m": DEFAULT_TICKETS, "seed": SEED})
    run = resumable.LongRun(game, name, dict(settings), warmup, stop, history_hash(part),
                            (part[0].period, part[-1].period))
    batches, tick = 0, ticker(f"{game} 分批", total)
    while not run.complete:
        strategy = make_strategy(name, game, DEFAULT_TICKETS, SEED)

        def judge(t: int):
            before = Counter(getattr(strategy, "statuses", {}))
            done = walk_forward(game, part, strategy, warmup=t, stop=t + 1)
            return done.periods, Counter(getattr(strategy, "statuses", {})) - before

        resumable.run_batch(run, judge, batch, math.inf, tick)
        batches += 1
    many = run.backtest()

    differ = [(a, b) for a, b in zip(one.periods, many.periods) if a != b]
    states = Counter(getattr(whole, "statuses", {})) != run.statuses
    limited = lambda p: p.time_limited or p.refine_limited  # noqa: E731
    wrong = ((one.game, one.history_hash, one.segment, one.warmup, len(one.periods))
             != (many.game, many.history_hash, many.segment, many.warmup, len(many.periods))
             or any(not (limited(a) or limited(b)) for a, b in differ)
             or (states and not any(map(limited, one.periods + many.periods))))
    code = 1 if wrong else 4 if differ or states else 0
    word = {0: "相符", 1: "不符", 4: "無法判定（有期達上限，不可重現）"}[code]
    print(f"{game} 分批與單次（{total} 期、分 {batches} 批）：{word}；不同期數={len(differ)}"
          f"；引擎狀態計數{'不同' if states else '相同'}", flush=True)
    return code


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="核對長回測分批與單次回測是否相同。")
    parser.add_argument("--data-dir", type=Path, required=True,
                        help="data_cli.py 的資料目錄（只讀）")
    parser.add_argument("--strategy", choices=STRATEGIES, default="engine",
                        help="engine：引擎（預設條件）；random：隨機對照")
    parser.add_argument("--periods", type=int, default=20,
                        help="每彩種判定最新區段的最後幾期（預設 20）")
    parser.add_argument("--batch", type=int, default=7, help="每批期數（預設 7）")
    args = parser.parse_args(argv)
    if not 1 <= args.batch < args.periods:
        parser.error("--batch 至少 1，且須小於 --periods")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    codes, without, game = [], [], ""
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
            codes.append(compare(game, found[-1], args.strategy, args.periods, args.batch))
    except KeyboardInterrupt:
        print("中斷：未完成，不是通過", flush=True)
        return 4
    except Exception as exc:  # a message or a traceback could quote a row: the kind only
        print(f"{game}: 無法核對（{type(exc).__name__}）", flush=True)
        return 2
    if not codes:
        return 3
    code = next((code for code in (1, 2, 4) if code in codes), 0)
    if without:
        print(f"總結：未全部核對（{'、'.join(without)} 沒有資料，未核對）", flush=True)
        return code or 3
    return code


if __name__ == "__main__":
    raise SystemExit(main())

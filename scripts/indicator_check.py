"""Recompute the S07 and S09 indicators apart from the product and compare, on the Owner's real data, on the Owner's computer (T-95, D-089).

    .venv\\Scripts\\python -I -B scripts\\indicator_check.py --data-dir DIR

Run it with the .venv of deploy/acceptance.md. DIR is the --data-dir of scripts/data_cli.py;
it is only read, and nothing is sent. In every period of every verified segment, from the
draws before it only, the gaps, the missing set, the S07 and S09 verdicts and every figure
of backtest/features.py are computed again here from SPEC 1.2 and ARCHITECTURE 6.8 and
compared with the product; the windows 20/50/100/500 that end each segment are compared too.
The derivation is tests/pending_real_data/S07_S09.md.

Shared with the product: only the loading and segmenting of the data (research_check.segments),
so this tool says nothing about the loader.

Printed: per item PASS / FAIL with the number of comparisons and of disagreements. No period,
date or drawn number, and of an exception only its class name. Exit codes: 0 all agree,
1 something disagrees, 2 the check could not run, 3 there is no data for one game or both
(what was compared is still printed, but it is not a full pass), 4 stopped by Ctrl+C.
"""
from __future__ import annotations

import argparse
import math
import sys
import time
from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import replace
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))  # -I does not add it

import numpy as np  # noqa: E402

from research_check import segments  # noqa: E402

from lotto_studio.backtest import condition_ratio, features  # noqa: E402
from lotto_studio.backtest.exclusion import appearances  # noqa: E402
from lotto_studio.domain.conditions import Condition  # noqa: E402
from lotto_studio.domain.games import GAMES  # noqa: E402
from lotto_studio.domain.models import Draw, parse_request  # noqa: E402
from lotto_studio.engine.context import build_context, data_gaps  # noqa: E402
from lotto_studio.engine.filters import build_predicate, mask_of  # noqa: E402
from lotto_studio.engine.verify import _lacks_data, _passes  # noqa: E402
from lotto_studio.stats import main_statistics  # noqa: E402
from lotto_studio.ui.analysis import measure  # noqa: E402

# typed from SPEC 0, 1.2 and ARCHITECTURE 6.8, not read from the product
POOL = {"L": 49, "P": 38}
THETAS = (1, 5, 10, 20, 50, 200)
RANGES = tuple((lo, hi) for lo in range(7) for hi in range(lo, 7))
LIMITS = (1, 2, 3, 4, 5)                  # S09 M
BAND_STARTS = (0, 5, 10, 20)              # 0-4, 5-9, 10-19, 20 and more
WINDOWS = (20, 50, 100, 500)


class Tally:
    """Comparisons made and failed, by item. Holds counts only."""

    def __init__(self) -> None:
        self.made: Counter = Counter()
        self.failed: Counter = Counter()

    def __call__(self, item: str, agrees: bool) -> None:
        self.made[item] += 1
        self.failed[item] += not agrees


def same(a: float | None, b: float | None) -> bool:
    return a is b is None or (a is not None and b is not None and math.isclose(a, b, abs_tol=1e-12))


# ---- the plain reading: SPEC applied to the draws one by one ------------------------------

def plain_gaps(n: int, history: Sequence[Draw]) -> dict[int, tuple[int, bool, list[int]]]:
    """x -> (periods since last drawn, never drawn, completed gaps in ascending order).
    A number never drawn has the number of periods as its gap (SPEC 1.2)."""
    at: dict[int, list[int]] = {x: [] for x in range(1, n + 1)}
    for t, draw in enumerate(history):
        for x in draw.main:
            at[x].append(t)
    size = len(history)
    return {x: (size - 1 - seen[-1] if seen else size, not seen,
                sorted(later - earlier - 1 for earlier, later in zip(seen, seen[1:])))
            for x, seen in at.items()}


def digits_of(numbers: Collection[int]) -> list[int]:
    """How many of the numbers end in 0..9, read off their decimal writing."""
    ends = Counter(str(x)[-1] for x in numbers)
    return [ends[str(d)] for d in range(10)]


def band_index(gap: int) -> int:
    return sum(gap >= start for start in BAND_STARTS) - 1


def plain_totals(n: int, history: Sequence[Draw]) -> tuple[list[int], list[int]]:
    """(sum of the six gaps before each judged draw, drawn numbers per band). A period is
    judged once every number has been drawn before it."""
    last: dict[int, int] = {}
    sums, bands = [], [0] * len(BAND_STARTS)
    for t, draw in enumerate(history):
        if len(last) == n:
            gaps = [t - 1 - last[x] for x in draw.main]
            sums.append(sum(gaps))
            for gap in gaps:
                bands[band_index(gap)] += 1
        last.update(dict.fromkeys(draw.main, t))
    return sums, bands


# ---- comparisons --------------------------------------------------------------------------

def check_gap_summary(tally: Tally, game: str, history: Sequence[Draw],
                      truth: dict[int, tuple[int, bool, list[int]]]) -> None:
    """The S07 extended figures of each number."""
    n, size = POOL[game], len(history)
    p = 6 / n
    summary = features.gap_summary(game, history)
    tally("S07 擴充指標", set(summary) == (set(truth) if size else set()))
    for x, got in summary.items():
        gap, never, between = truth[x]
        half = len(between) // 2
        tally("S07 擴充指標", (got.current, got.never_seen, got.completed)
              == (gap, never, len(between))
              and got.longest == (between[-1] if between else None)
              and same(got.mean, sum(between) / len(between) if between else None)
              and same(got.median, (between[half] + between[-half - 1]) / 2 if between else None)
              # P(g <= current) as the sum of the geometric law, not as the product's 1-q^k
              and same(got.percentile, math.fsum(p * (1 - p) ** i for i in range(gap + 1)))
              and same(got.multiple, gap * 6 / (n - 6)))


def check_stats_gaps(tally: Tally, game: str, history: Sequence[Draw],
                     truth: dict[int, tuple[int, bool, list[int]]]) -> None:
    """The gaps of the statistics page."""
    size = len(history)
    stats = main_statistics(history, game)
    tally("S07 統計頁遺漏",
          stats.gaps == ({x: None if never else gap for x, (gap, never, _) in truth.items()}
                         if size else {})
          and stats.never_seen == ([x for x, v in truth.items() if v[1]] if size else []))


def check_tails(tally: Tally, game: str, history: Sequence[Draw]) -> None:
    """S09: the tail gaps and how the tails were spread."""
    size = len(history)
    rows = [digits_of(d.main) for d in history]
    ages = []
    for d in range(10) if size else ():
        at = [t for t, row in enumerate(rows) if row[d]]
        ages.append((size - 1 - at[-1], False) if at else (size, True))
    tally("S09 尾數遺漏", list(features.tail_gaps(game, history)) == ages)
    held, kinds, most = features.tail_tally(appearances(game, history))
    different = Counter(sum(c > 0 for c in row) for row in rows)
    fullest = Counter(max(row) for row in rows)
    tally("S09 尾數分布", held.tolist() == [sum(row[d] > 0 for row in rows) for d in range(10)]
          and kinds.tolist() == [different[k] for k in range(7)]
          and most.tolist() == [fullest[k] for k in range(7)])


def check_gap_totals(tally: Tally, game: str, history: Sequence[Draw]) -> None:
    """S07: the sum of the gaps before each draw and the bands the numbers came from."""
    n = POOL[game]
    sums, bands = plain_totals(n, history)
    got = features.gap_totals(game, history)
    tally("S07 遺漏總和與區間", got.periods == len(sums)
          and same(got.mean_sum, sum(sums) / len(sums) if sums else None)
          and (got.bands is None if not sums else got.bands is not None
               and len(got.bands) == len(bands)
               and all(same(share, count / (6 * len(sums)))
                       for share, count in zip(got.bands, bands))))


def check_indicators(tally: Tally, game: str, history: Sequence[Draw]) -> None:
    """Every figure shown about a history (the empty one gives nothing)."""
    truth = plain_gaps(POOL[game], history)
    check_gap_summary(tally, game, history, truth)
    check_stats_gaps(tally, game, history, truth)
    check_tails(tally, game, history)
    check_gap_totals(tally, game, history)


def check_combination(tally: Tally, game: str, history: Sequence[Draw],
                      main: tuple[int, ...]) -> None:
    """S07 and S09 of one ascending six-number combination, as known from ``history``."""
    n, size = POOL[game], len(history)
    truth = plain_gaps(n, history)
    base = replace(parse_request({"game": game, "m": 1}), history=tuple(history))
    row = np.array([main], dtype=np.int16)
    mask = np.array([mask_of(row[0])], dtype=np.uint64)

    for theta in THETAS:
        conditions = {cid: replace(c, enabled=cid == "S07",
                                   params={**c.params, "theta": theta} if cid == "S07"
                                   else c.params)
                      for cid, c in base.conditions.items()}
        request = replace(base, conditions=conditions)
        params = conditions["S07"].params
        ctx = build_context(request)
        short = size < max(50, theta)
        tally("S07 缺資料暫停", ("S07" in data_gaps(request)) == short
              and _lacks_data("S07", params, request) == short)
        missing = {x for x, (gap, _, _) in truth.items() if gap >= theta}
        unseen = {x for x, v in truth.items() if v[1]} if size else set()
        tally("S07 遺漏集合", set(np.flatnonzero(ctx.missing).tolist()) == missing
              and set(ctx.never_seen) == unseen)
        count = len(missing & set(main))
        tally("S07 畫面量值", measure("S07", params, main, ctx) == (count,))
        k = len(missing)
        for lo, hi in RANGES:
            condition = Condition(True, False, {"theta": theta, "range": (lo, hi)})
            want = lo <= count <= hi
            tally("S07 引擎篩選", bool(build_predicate("S07", condition, ctx)(row, mask)[0]) == want)
            tally("S07 覆核器", _passes("S07", condition.params, main, request) == want)
            tally("S07 通過占比", same(condition_ratio.share_of(n, k, (lo, hi)), sum(
                comb(k, h) * comb(n - k, 6 - h) for h in range(lo, hi + 1)) / comb(n, 6)))

    ends = digits_of(main)
    ctx = build_context(replace(base, conditions={
        cid: replace(c, enabled=cid == "S09") for cid, c in base.conditions.items()}))
    for limit in LIMITS:
        condition = Condition(True, False, {"M": limit})
        want = max(ends) <= limit
        tally("S09 引擎篩選", bool(build_predicate("S09", condition, ctx)(row, mask)[0]) == want)
        tally("S09 覆核器", _passes("S09", condition.params, main, base) == want)
        tally("S09 畫面量值", measure("S09", condition.params, main, ctx) == (max(ends),))
    tally("S09 尾數組成", list(features.tail_counts(game, main)) == ends)

    got = features.ticket_gaps(game, history, main)
    if not size:
        tally("S07 單注遺漏總和", got is None)
        return
    mine = [truth[x][0] for x in main]
    tally("S07 單注遺漏總和", got is not None and got.total == sum(mine)
          and list(got.bands) == [sum(band_index(g) == i for g in mine)
                                  for i in range(len(BAND_STARTS))]
          and got.lower_bound == any(truth[x][1] for x in main))
    previous = history[-1].main
    tally("S09 尾數重疊", features.shared_tails(game, main, previous)
          == sum(a > 0 and b > 0 for a, b in zip(ends, digits_of(previous))))


def check_segment(tally: Tally, game: str, part: Sequence[Draw]) -> None:
    """Every period from the draws before it, the state after the last one, and the windows."""
    told = time.monotonic()
    for t in range(len(part) + 1):
        check_indicators(tally, game, part[:t])
        if t < len(part):  # the drawn six stand as the combination to judge
            check_combination(tally, game, part[:t], tuple(sorted(part[t].main)))
        if time.monotonic() - told >= 10:
            told = time.monotonic()
            print(f"  {game} {t}/{len(part)}", file=sys.stderr, flush=True)
    for window in WINDOWS:
        if window < len(part):
            check_indicators(tally, game, part[-window:])


def report(game: str, tally: Tally) -> bool:
    for item in sorted(tally.made):
        print(f"{game} {item}: {'FAIL' if tally.failed[item] else 'PASS'}"
              f"  比對={tally.made[item]}  不符={tally.failed[item]}", flush=True)
    return not +tally.failed


def verdict(good: bool, without: Sequence[str]) -> tuple[str, int]:
    """The closing line and exit code once something was compared; ``without`` names the games
    that had no data. All agree is said only when every game was compared."""
    missing = f"（{'、'.join(without)} 沒有資料，未核對）" if without else ""
    if not good:
        return f"總結：有不符{missing}", 1
    if without:
        return f"總結：已核對的部分相符，但未全部核對{missing}", 3
    return "總結：全部相符", 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    seen, good, game, without = 0, True, "", []
    try:
        for game in GAMES:
            path = args.data_dir / "observations" / f"draws_{game}.csv"
            if not path.is_file():
                print(f"{game}: 沒有資料檔", flush=True)
                without.append(game)
                continue
            # a header alone is no data, not a failure to run
            parts = segments(path) if len(path.read_bytes().splitlines()) > 1 else []
            if not any(parts):
                print(f"{game}: 沒有已驗證的連續區段", flush=True)
                without.append(game)
                continue
            tally = Tally()
            for part in parts:
                seen += len(part)
                check_segment(tally, game, part)
            good = report(game, tally) and good
    except KeyboardInterrupt:
        print("中斷：未完成，不是通過", flush=True)
        return 4
    except Exception as exc:  # a message or a traceback could quote a row: the kind only
        print(f"{game}: 無法核對（{type(exc).__name__}）", flush=True)
        return 2
    if not seen:
        return 3
    line, code = verdict(good, without)
    print(line, flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())

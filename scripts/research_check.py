"""Check the T-83 exclusion rules and condition tests on the Owner's real data, on the Owner's computer (D-089).

    .venv\\Scripts\\python -I -B scripts\\research_check.py --data-dir DIR [--slow]

Run it with the .venv of deploy/acceptance.md. DIR is the --data-dir of scripts/data_cli.py; it is only read, and nothing is sent. Each
rule is computed twice, by the vectorised module and by the plain reading below that sees
only the draws before each period, and the two must agree in every period. The conditions
are compared with the separate reading of scripts/real_data_checks.py; the closed forms of
S06, S07 and S14 also with a full count at three periods. --slow adds S13, which counts
every combination in every period.

Printed: per rule PASS / FAIL, how often it triggered, its rating and the figures of
ARCHITECTURE 6.7; then how often rules give way when all apply. No period, date or drawn number. Exit codes: 0 all agree, 1 a rule disagrees, 2 the check could not run,
3 there is no data.
"""
from __future__ import annotations

import argparse
import math
import sys
import time
from collections import Counter
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))  # -I does not add it

import numpy as np  # noqa: E402

from real_data_checks import Past, holds  # noqa: E402

from lotto_studio.backtest import condition_ratio, exclusion, features, incremental, metrics  # noqa: E402
from lotto_studio.domain.conditions import CONDITION_IDS  # noqa: E402
from lotto_studio.domain.games import GAMES, PICK  # noqa: E402
from lotto_studio.domain.models import Draw  # noqa: E402
from lotto_studio.engine.combos import iter_blocks  # noqa: E402


def segments(path: Path) -> list[list[Draw]]:
    """The verified segments of one stored observation file, oldest first."""
    import pandas as pd

    from lotto_studio.data import draws, quality

    resolved, report = quality.assess(draws.load_canonical(path.read_bytes()))
    out = []
    for segment in report["segments"]:
        rows = resolved.clean[resolved.clean["period"].between(
            segment["first_period"], segment["last_period"])]
        out.append([Draw(str(r.period), str(r.draw_date),
                         tuple(sorted(int(getattr(r, m)) for m in draws.MAIN)),
                         None if pd.isna(r.extra) else int(r.extra))
                    for r in rows.sort_values("period").itertuples(index=False)])
    return out


def plain(game: str, rule: exclusion.Rule, past: list[Draw]) -> set[int]:
    """What the rule leaves out of the next draw, read straight off its definition."""
    numbers, code, a = range(1, GAMES[game].n + 1), rule.code, rule.args

    def count(window: int) -> Counter:
        return Counter(x for d in past[-window:] for x in d.main)

    def gap(x: int) -> int:
        return next((i for i, d in enumerate(reversed(past)) if x in d.main), len(past))

    def top(window: int, size: int) -> set[int]:
        times = count(window)
        return set(sorted(numbers, key=lambda x: (-times[x], gap(x), x))[:size])

    need = {"X01": a[:1], "X02": a[:1], "X05": a[:1], "X07": a[:1],
            "X10": (max(exclusion.X10_WINDOWS),)}.get(code, (1,))[0]
    if len(past) < need:
        return set()
    if code == "X01":
        return {x for x in numbers if all(x in d.main for d in past[-int(a[0]):])}
    if code == "X02":
        times = count(int(a[0]))
        return {x for x in numbers if times[x] >= a[1]}
    if code == "X03":
        return set(past[-1].main)
    if code == "X04":
        near = {x + s for x in past[-1].main for s in range(-int(a[0]), int(a[0]) + 1)}
        return (near & set(numbers)) - set(past[-1].main)
    if code == "X05":
        return top(int(a[0]), int(a[1]))
    if code in ("X06", "X07"):
        least = exclusion.tail_gap(game, a[0]) if code == "X06" else a[0]
        return {x for x in numbers if gap(x) >= least}
    if code == "X09":
        return set() if past[-1].extra is None else {past[-1].extra}
    tops = [top(w, exclusion.X10_TOP) for w in exclusion.X10_WINDOWS]
    return {x for x in numbers if sum(x in t for t in tops) >= a[0]}


TICKETS = 5  # tickets used for the room and relaxation figures


def label(rule: exclusion.Rule) -> str:
    return f"{rule.code}({','.join(f'{x:g}' for x in rule.args)})"


def plain_chance(game: str, left_out: set[int], drawn: tuple[int, ...]) -> float | None:
    """A random ticket of the allowed numbers holds 3 or more drawn ones."""
    pool, inside = GAMES[game].n - len(left_out), len(set(drawn) - left_out)
    if pool < PICK:
        return None
    return sum(comb(inside, x) * comb(pool - inside, PICK - x)
               for x in range(3, inside + 1)) / comb(pool, PICK)


def plain_relaxed(game: str, rules: list[tuple[exclusion.Rule, set[int]]]) -> set:
    """Keep each rule, in registration order, if 6 x TICKETS numbers still remain."""
    used, out = set(), set()
    for rule, values in rules:
        if GAMES[game].n - len(used | values) >= PICK * TICKETS:
            used |= values
        elif values:
            out.add(rule)
    return out


def same(a: float | None, b: float | None) -> bool:
    return a is b is None or (a is not None and b is not None and math.isclose(a, b, abs_tol=1e-12))


def percent(x: float | None) -> str:
    return "—" if x is None else f"{100 * x:.3f}%"


def check(game: str, parts: list[list[Draw]]) -> bool:
    """Print one line per rule; True when every period of every rule agrees."""
    good, rules = True, exclusion.registered(game)
    started = time.perf_counter()
    masks = {rule: [exclusion.excluded(game, rule, part) for part in parts] for rule in rules}
    seconds = time.perf_counter() - started
    for rule in rules:
        hits, sizes, wrong, chances, roomy = [], [], 0, [], []
        for part, mask in zip(parts, masks[rule]):
            for t, draw in enumerate(part):
                got = set((np.flatnonzero(mask[t]) + 1).tolist())
                expected = plain(game, rule, part[:t])
                wrong += got != expected
                if expected:
                    chances.append(plain_chance(game, expected, draw.main))
                    roomy.append(GAMES[game].n - len(expected) >= PICK * TICKETS)
            h, k = exclusion.outcome(mask, exclusion.appearances(game, part))
            hits.append(h)
            sizes.append(k)
        h, k = np.concatenate(hits), np.concatenate(sizes)
        found = exclusion.assess(game, h, k)
        figures = metrics.measure(game, h, k, m=TICKETS)
        chances = [c for c in chances if c is not None]
        wrong += not same(figures.hit, math.fsum(chances) / len(chances) if chances else None)
        wrong += not same(figures.room, sum(roomy) / len(roomy) if roomy else None)
        print(f"{game} {label(rule)}: {'PASS' if not wrong else 'FAIL'}"
              f"  不符={wrong}  觸發={found.triggers}  評級={found.rating}"
              f"  誤排率={percent(figures.mistaken)}  完整保留={percent(found.retention)}"
              f"（基準 {percent(found.retention_base)}）  中3以上={percent(figures.hit)}"
              f"  {TICKETS}注可行={percent(figures.room)}")
        good = good and not wrong
    print(f"{game} 基準：誤排率={percent(PICK / GAMES[game].n)}"
          f"  中3以上={percent(metrics.hit_baseline(game))}")
    joined = [(rule, np.concatenate(masks[rule])) for rule in rules]
    started = time.perf_counter()
    metrics.relaxation(game, TICKETS, joined)
    giving = time.perf_counter() - started
    print(f"{game} 整段重算耗時={seconds + giving:.2f} 秒"
          f"（規則遮罩 {seconds:.2f}＋併用放寬 {giving:.2f}，{TICKETS}注）")
    together = check_together(game, parts, masks)
    unseen = check_never_seen(game, parts)
    extended = check_incremental(game, parts, masks)  # all always run and print
    return together and unseen and extended and good


def check_together(game: str, parts: list[list[Draw]], masks: dict) -> bool:
    """All rules at once: how often each had to give way for TICKETS tickets."""
    rules = exclusion.registered(game)
    joined = [(rule, np.concatenate(masks[rule])) for rule in rules]
    shares, any_share = metrics.relaxation(game, TICKETS, joined)
    triggered: Counter = Counter()
    dropped: Counter = Counter()
    periods = any_dropped = 0
    for t in range(len(joined[0][1])):
        sets = [(rule, set((np.flatnonzero(mask[t]) + 1).tolist())) for rule, mask in joined]
        out = plain_relaxed(game, sets)
        periods += 1
        any_dropped += bool(out)
        triggered.update(rule for rule, values in sets if values)
        dropped.update(out)
    wrong = sum(not same(shares[r], dropped[r] / triggered[r] if triggered[r] else None)
                for r in rules)
    wrong += not same(any_share, any_dropped / periods if periods else None)
    print(f"{game} 併用放寬（{TICKETS}注）: {'PASS' if not wrong else 'FAIL'}"
          f"  不符={wrong}  有放寬的期數={percent(any_share)}")
    for rule in rules:
        if shares[rule]:
            print(f"{game}   放寬率 {label(rule)}={percent(shares[rule])}")
    return not wrong


def check_incremental(game: str, parts: list[list[Draw]], masks: dict) -> bool:
    """Extending period by period (the last ones) and in blocks equals the full recompute."""
    wrong, slowest = 0, 0.0
    rules = exclusion.registered(game)
    for i, part in enumerate(parts):
        full = np.stack([masks[rule][i] for rule in rules])
        cut = max(len(part) - 50, 0)
        state = None
        for end in (cut // 2, cut):
            state = incremental.with_relaxation(incremental.update(state, game, part[:end]), TICKETS)
        for t in range(cut, len(part)):
            started = time.perf_counter()
            state = incremental.with_relaxation(
                incremental.update(state, game, part[:t + 1]), TICKETS)
            slowest = max(slowest, time.perf_counter() - started)
        relaxed = metrics.dropped_by_period(game, TICKETS, rules, full)
        wrong += int(((state.masks != full).any(axis=(0, 2))
                      | (state.dropped[TICKETS] != relaxed).any(axis=0)).sum())
    print(f"{game} 增量: {'PASS' if not wrong else 'FAIL'}  不符期數={wrong}"
          f"  新增一期最長耗時={slowest * 1000:.1f} 毫秒")
    return not wrong


def check_never_seen(game: str, parts: list[list[Draw]]) -> bool:
    wrong = 0
    for part in parts:
        flags, seen = exclusion.never_seen(game, part), set()
        for t, draw in enumerate(part):
            expected = set(range(1, GAMES[game].n + 1)) - seen
            wrong += set((np.flatnonzero(flags[t]) + 1).tolist()) != expected
            seen.update(draw.main)
    print(f"{game} never_seen: {'PASS' if not wrong else 'FAIL'}  不符期數={wrong}")
    return not wrong


def plain_share(game: str, cid: str, params, past: Past) -> float:
    """pi by counting every combination with the plain reading."""
    n = GAMES[game].n
    passed = sum(int(holds(cid, params, chunk, past).sum()) for chunk, _ in iter_blocks(n))
    return passed / comb(n, PICK)


def check_conditions(game: str, parts: list[list[Draw]], slow: bool) -> bool:
    """Print one line per condition; True when every period agrees."""
    ids = tuple(c for c in CONDITION_IDS if slow or c != "S13")
    conditions = condition_ratio.request_for(game).conditions
    series = [condition_ratio.observe(game, part, ids) for part in parts]
    longest = max(range(len(parts)), key=lambda i: len(parts[i]))
    size = len(parts[longest])
    sampled = {t for t in (size // 3, 2 * size // 3, size - 1) if t >= 0}
    wrong: Counter = Counter()
    for i, (part, got) in enumerate(zip(parts, series)):
        for t, draw in enumerate(part):
            past = Past(tuple(part[:t]), GAMES[game].n)
            row = np.array([sorted(draw.main)], dtype=np.int64)
            for cid in ids:
                params, passed, share = conditions[cid].params, got[cid].passed[t], got[cid].share[t]
                if cid == "S01":
                    near = {x for x in range(1, past.n + 1) if x not in past.previous
                            and any(abs(x - d) <= params["r"] for d in past.previous)}
                    wrong[cid] += (share, passed) != (len(near), len(near & set(draw.main)))
                elif past.lacking(cid, params):
                    wrong[cid] += not math.isnan(share)
                else:
                    wrong[cid] += bool(passed) != bool(holds(cid, params, row, past)[0])
                    if cid in ("S06", "S07", "S14") and i == longest and t in sampled:
                        wrong[cid] += abs(share - plain_share(game, cid, params, past)) > 1e-12
    good = True
    for cid in ids:
        found = condition_ratio.assess(game, cid, [s[cid] for s in series])
        print(f"{game} {cid}: {'PASS' if not wrong[cid] else 'FAIL'}"
              f"  不符={wrong[cid]}  可判期數={found.triggers}  評級={found.rating}")
        good = good and not wrong[cid]
    if not slow:
        print(f"{game} S13: 未核對（加 --slow）")
    return good


def check_features(game: str, parts: list[list[Draw]]) -> bool:
    """S07 and S09 gaps at the end of every segment, against a plain reading."""
    wrong, numbers = 0, range(1, GAMES[game].n + 1)
    for part in parts:
        gaps = features.gap_summary(game, part)
        for x in numbers:
            at = [t for t, d in enumerate(part) if x in d.main]
            between = sorted(b - a - 1 for a, b in zip(at, at[1:]))
            half = len(between) // 2
            got = gaps[x]
            wrong += got.current != (len(part) - 1 - at[-1] if at else len(part))
            wrong += got.never_seen != (not at) or got.completed != len(between)
            wrong += got.longest != (between[-1] if between else None)
            wrong += not same(got.mean, sum(between) / len(between) if between else None)
            wrong += not same(got.median, (between[half] + between[-half - 1]) / 2
                              if between else None)
        for d, (current, never) in enumerate(features.tail_gaps(game, part)):
            at = [t for t, draw in enumerate(part) if any(x % 10 == d for x in draw.main)]
            wrong += current != (len(part) - 1 - at[-1] if at else len(part)) or never != (not at)
    for part in parts:
        sums, bands, since = [], Counter(), {}
        for t, draw in enumerate(part):
            if len(since) == len(numbers):
                gaps = [t - 1 - since[x] for x in draw.main]
                sums.append(sum(gaps))
                bands.update(sum(g >= edge for edge in features.GAP_BANDS) - 1 for g in gaps)
            since.update(dict.fromkeys(draw.main, t))
        got = features.gap_totals(game, part)
        wrong += got.periods != len(sums)
        wrong += not same(got.mean_sum, sum(sums) / len(sums) if sums else None)
        wrong += any(not same(share, bands[i] / (PICK * len(sums)))
                     for i, share in enumerate(got.bands or ()))
    print(f"{game} 遺漏、遺漏總和、區間分布與尾數遺漏: {'PASS' if not wrong else 'FAIL'}  不符={wrong}")
    return not wrong


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--slow", action="store_true")
    args = parser.parse_args(argv)
    data_dir = args.data_dir
    seen, good = 0, True
    for game in GAMES:
        path = data_dir / "observations" / f"draws_{game}.csv"
        if not path.is_file():
            print(f"{game}: 沒有資料檔")
            continue
        try:
            parts = segments(path)
            if not parts:
                print(f"{game}: 沒有已驗證的連續區段")
                continue
            seen += sum(map(len, parts))
            good = check(game, parts) and good
            good = check_conditions(game, parts, args.slow) and good
            good = check_features(game, parts) and good
        except Exception as exc:  # a message or a traceback could quote a row: the kind only
            print(f"{game}: 無法核對（{type(exc).__name__}）")
            return 2
    if not seen:
        return 3
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Check the T-83 exclusion rules and condition tests on the Owner's real data, on the Owner's computer (D-089).

    .venv\\Scripts\\python -I -B scripts\\research_check.py --data-dir DIR [--slow]

Run it with the .venv of deploy/acceptance.md. DIR is the --data-dir of scripts/data_cli.py; it is only read, and nothing is sent. Each
rule is computed twice, by the vectorised module and by the plain reading below that sees
only the draws before each period, and the two must agree in every period. The conditions
are compared with the separate reading of scripts/real_data_checks.py; the closed forms of
S06, S07 and S14 also with a full count at three periods. --slow adds S13, which counts
every combination in every period.

Printed: per rule PASS / FAIL, how often it triggered and its rating. No period, date or
drawn number. Exit codes: 0 all agree, 1 a rule disagrees, 2 the check could not run,
3 there is no data.
"""
from __future__ import annotations

import argparse
import math
import sys
from collections import Counter
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))  # -I does not add it

import numpy as np  # noqa: E402

from real_data_checks import Past, holds  # noqa: E402

from lotto_studio.backtest import condition_ratio, exclusion  # noqa: E402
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


def check(game: str, parts: list[list[Draw]]) -> bool:
    """Print one line per rule; True when every period of every rule agrees."""
    good = True
    for rule in exclusion.registered(game):
        hits, sizes, wrong = [], [], 0
        for part in parts:
            mask = exclusion.excluded(game, rule, part)
            for t in range(len(part)):
                got = set((np.flatnonzero(mask[t]) + 1).tolist())
                wrong += got != plain(game, rule, part[:t])
            h, k = exclusion.outcome(mask, exclusion.appearances(game, part))
            hits.append(h)
            sizes.append(k)
        found = exclusion.assess(game, np.concatenate(hits), np.concatenate(sizes))
        args = ",".join(f"{x:g}" for x in rule.args)
        print(f"{game} {rule.code}({args}): {'PASS' if not wrong else 'FAIL'}"
              f"  不符期數={wrong}  觸發={found.triggers}  評級={found.rating}")
        good = good and not wrong
    return good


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
        except Exception as exc:  # a message or a traceback could quote a row: the kind only
            print(f"{game}: 無法核對（{type(exc).__name__}）")
            return 2
    if not seen:
        return 3
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())

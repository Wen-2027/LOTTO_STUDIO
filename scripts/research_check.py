"""Check the T-83 exclusion rules and condition tests on the Owner's real data, on the Owner's computer (D-089).

    .venv\\Scripts\\python -I -B scripts\\research_check.py --data-dir DIR [--slow]
        [--state FILE] [--minutes N]

Run it with the .venv of deploy/acceptance.md. DIR is the --data-dir of scripts/data_cli.py; it is only read, and nothing is sent. Each
rule is computed twice, by the vectorised module and by the plain reading below that sees
only the draws before each period, and the two must agree in every period. The conditions
are compared with the separate reading of scripts/real_data_checks.py; the closed forms of
S06, S07 and S14 also with a full count at three periods. --slow adds S13, counted
incrementally (backtest/cooccurrence.py), with a full count at the last period of each block.
What is registered for re-verification (backtest/reverify.py) is rated over its later periods.
The next draw's sets of the selection page (backtest.combine.next_draw) are compared too.

The work is cut into items (per game: the rules, the conditions, the gap figures, and S13 in
blocks of S13_BLOCK periods). With --state each finished item is written to FILE (the printed
lines, and for S13 the running totals of its test; no draw) and not run again
for the same code and data; --minutes starts no further item once N minutes have passed.
FILE must lie outside DIR and the program folder, and be new or a state file of this tool;
anything else is refused (exit 2) and left unchanged.
Progress goes to stderr. An interrupted or unfinished run is not a PASS, nor is a run in
which one game had no data (「未全部核對」).

Printed: per rule PASS / FAIL, how often it triggered, its rating and the figures of
ARCHITECTURE 6.7; then how often rules give way when all apply. No period, date or drawn number. Exit codes: 0 all agree, 1 a rule disagrees, 2 the check could not run,
3 there is no data for one game or both (what was compared is still printed, but it is not a
full pass; as indicator_check.py),
4 unfinished (time limit or Ctrl+C).
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import math
import re
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))  # -I does not add it

import numpy as np  # noqa: E402

from real_data_checks import Past, holds  # noqa: E402

from lotto_studio.backtest import (combine, condition_ratio, cooccurrence,  # noqa: E402
                                   exclusion, exclusion_state, features, incremental, metrics,
                                   research_state, reverify)
from lotto_studio.data.store import write_atomic  # noqa: E402
from lotto_studio.domain.conditions import CONDITION_IDS  # noqa: E402
from lotto_studio.domain.games import GAMES, PICK  # noqa: E402
from lotto_studio.domain.models import Draw  # noqa: E402
from lotto_studio.engine.combos import iter_blocks  # noqa: E402


def verified(content: bytes) -> tuple[list[list[Draw]], list[list[int]]]:
    """One parse of one snapshot of a stored observation file: its verified segments, oldest
    first, and in the same order the years each one joins by D-052 (the quality report)."""
    import pandas as pd

    from lotto_studio.data import draws, quality

    resolved, report = quality.assess(draws.load_canonical(content))
    out = []
    for segment in report["segments"]:
        rows = resolved.clean[resolved.clean["period"].between(
            segment["first_period"], segment["last_period"])]
        out.append([Draw(str(r.period), str(r.draw_date),
                         tuple(sorted(int(getattr(r, m)) for m in draws.MAIN)),
                         None if pd.isna(r.extra) else int(r.extra))
                    for r in rows.sort_values("period").itertuples(index=False)])
    return out, [segment.get("corroborated_boundaries", []) for segment in report["segments"]]


def segments(path: Path) -> list[list[Draw]]:
    """The verified segments of one stored observation file, oldest first."""
    return verified(path.read_bytes())[0]


def game_data(data_dir: Path, game: str) -> tuple[list[list[Draw]], list[list[int]]]:
    """`verified` of one game's observation file, read once. No file, or a header alone, is
    no data rather than a failure to run."""
    path = data_dir / "observations" / f"draws_{game}.csv"
    content = path.read_bytes() if path.is_file() else b""
    return verified(content) if len(content.splitlines()) > 1 else ([], [])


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
    extended = check_incremental(game, parts, masks)
    resumed = check_resume(game, parts, masks)
    upcoming = check_next(game, parts, masks)  # all always run and print
    return together and unseen and extended and resumed and upcoming and good


def check_next(game: str, parts: list[list[Draw]], masks: dict) -> bool:
    """The next draw's sets (T-187), worked out from the draws before it alone, for the first
    101 periods of each segment, the last 50 and the one after it: the same as the row of the
    full mask (no later draw is read), after the end the same as the plain reading; combined
    for TICKETS tickets they give way as the plain reading does."""
    rules, wrong, compared = exclusion.registered(game), 0, 0
    for i, part in enumerate(parts):
        ends = {*range(min(len(part), 101)), *range(max(len(part) - 50, 0), len(part) + 1)}
        for t in sorted(ends):
            expected = [(rule, set((np.flatnonzero(masks[rule][i][t]) + 1).tolist())
                         if t < len(part) else plain(game, rule, part)) for rule in rules]
            sets, got = combine.next_draw(game, TICKETS, rules, part[:t])
            out = plain_relaxed(game, expected)
            kept = set().union(*(values for rule, values in expected if rule not in out))
            compared += 1
            wrong += (any(sets[rule] != values for rule, values in expected)
                      or set(got.relaxed) != out or got.excluded != kept or not got.feasible)
    print(f"{game} 下一期排除（{TICKETS}注）: {'PASS' if not wrong else 'FAIL'}"
          f"  比對期數={compared}  不符期數={wrong}")
    return not wrong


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


def upto(parts: list[list[Draw]], count: int) -> list[list[Draw]]:
    """The first `count` periods, the segments kept apart."""
    out = []
    for part in parts:
        out.append(part[:count])
        count -= len(out[-1])
    return [part for part in out if part]


def cannot_go_on(game: str, parts: list[list[Draw]], state: exclusion_state.State) -> bool:
    try:
        exclusion_state.go_on(game, parts, state)
    except exclusion_state.Rejected:
        return True
    return False


def check_resume(game: str, parts: list[list[Draw]], masks: dict) -> bool:
    """Totals saved to a file and gone on with (T-93) equal one pass bit for bit, which
    equals the figures from the full masks; histories that do not fit are refused."""
    total, slowest = sum(map(len, parts)), 0.0
    once = exclusion_state.go_on(game, parts)
    found = exclusion_state.findings(once)
    wrong = 0
    for rule in exclusion.registered(game):
        h, k = zip(*(exclusion.outcome(mask, exclusion.appearances(game, part))
                     for part, mask in zip(parts, masks[rule])))
        whole = exclusion.assess(game, np.concatenate(h), np.concatenate(k))
        wrong += found[label(rule)] != whole
    ends = [sum(map(len, parts[:i + 1])) for i in range(len(parts))]
    for cut in sorted({0, total // 2, max(total - 1, 0), total, *ends}):
        early = upto(parts, cut)
        blob = exclusion_state.dump(exclusion_state.go_on(game, early))
        loaded = exclusion_state.load(blob, game, parts)
        wrong += exclusion_state.go_on(game, parts, loaded) != once
    state = exclusion_state.go_on(game, upto(parts, max(total - 50, 0)))
    for end in range(max(total - 50, 0) + 1, total + 1):
        started = time.perf_counter()
        state = exclusion_state.go_on(game, upto(parts, end), state)
        slowest = max(slowest, time.perf_counter() - started)
    wrong += state != once
    last = next((part for part in reversed(parts) if part), [])
    if len(last) > 1:  # shorter, beginning gone, out of order, repeated
        before = [part for part in parts if part][:-1]
        for bad in (before + [last[:-1]], before + [last[1:]],
                    before + [last[:-2] + [last[-1], last[-2]]], before + [last + last[-1:]]):
            wrong += not cannot_go_on(game, bad, once)
    if total > 1:  # long enough but another beginning: the fingerprint has to catch it
        half = exclusion_state.go_on(game, upto(parts, total // 2))
        first, *rest = [part for part in parts if part]
        wrong += not cannot_go_on(game, [first[1:], *rest], half)
    print(f"{game} 排除規則接續: {'PASS' if not wrong else 'FAIL'}  不符={wrong}"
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


def ticker(title: str, total: int, every: float = 10.0) -> Callable[[int], None]:
    """Now and then says on stderr how far a long loop is and about how long is left."""
    started = last = time.monotonic()

    def tick(done: int) -> None:
        nonlocal last
        now = time.monotonic()
        if done and now - last >= every:
            last = now
            left = (now - started) / done * max(total - done, 0)
            print(f"  {title} {done}/{total}，約剩 {left:.0f} 秒", file=sys.stderr, flush=True)

    return tick


def disagrees(cid: str, params, draw: Draw, past: Past, passed, share: float) -> bool:
    """One condition in one period against the plain reading."""
    if cid == "S01":
        near = {x for x in range(1, past.n + 1) if x not in past.previous
                and any(abs(x - d) <= params["r"] for d in past.previous)}
        return (share, passed) != (len(near), len(near & set(draw.main)))
    if past.lacking(cid, params):
        return not math.isnan(share)
    row = np.array([sorted(draw.main)], dtype=np.int64)
    return bool(passed) != bool(holds(cid, params, row, past)[0])


def refused(blob: bytes, game: str, ids: tuple[str, ...], history) -> bool:
    try:
        research_state.load(blob, game, ids, history)
    except research_state.Rejected:
        return True
    return False


def check_condition_increment(game: str, parts: list[list[Draw]], ids: tuple[str, ...],
                              series: list, fixed: float, full: float) -> bool:
    """Stop halfway and before the newest period of each segment, save the progress file,
    load it against all segments and go on: the totals must be exactly those of one pass
    over them. The file must be refused once its beginning is gone or its history is
    shorter. Also says what one added period costs, loading included; neither time includes
    the counts for the fixed shares, made once per process."""
    wrong, slowest, before = 0, 0.0, 0
    once = {cid: condition_ratio.Running(cid) for cid in ids}
    for whole in series:
        for cid in ids:
            once[cid].add(game, whole[cid])
    once = {cid: test.kept() for cid, test in once.items()}
    for i, part in enumerate(parts):
        if not part:
            continue
        for cut in sorted({before + len(part) // 2, before + len(part) - 1}):
            _, kept = condition_ratio.go_on(game, condition_ratio.upto(parts, cut), ids)
            blob = research_state.dump(game, kept)
            started = time.perf_counter()
            _, (_, got) = condition_ratio.go_on(
                game, parts, ids, research_state.load(blob, game, ids, parts))
            if cut == before + len(part) - 1:
                slowest = max(slowest, time.perf_counter() - started)
            wrong += sum(got[cid] != once[cid] for cid in ids)
            if cut:
                first = next(n for n, segment in enumerate(parts) if segment)
                headless = [segment[1:] if n == first else segment
                            for n, segment in enumerate(parts)]
                wrong += not refused(blob, game, ids, headless)
                wrong += not refused(blob, game, ids, condition_ratio.upto(parts, cut - 1))
        before += len(part)
    print(f"{game} 條件增量（不含 S13）: {'PASS' if not wrong else 'FAIL'}  不符組數={wrong}"
          f"  固定占比計數（一次性）={fixed:.2f} 秒  全量耗時={full:.2f} 秒"
          f"  新增一期最長耗時={slowest * 1000:.1f} 毫秒")
    return not wrong


def check_conditions(game: str, parts: list[list[Draw]]) -> bool:
    """One line per condition but S13 (check_s13), then one for adding a period; True when
    all agree."""
    ids = tuple(c for c in CONDITION_IDS if c != "S13")
    conditions = condition_ratio.request_for(game).conditions
    total = sum(map(len, parts))
    seen_before, series = 0, []
    count = ticker(f"{game} 條件計算", total)
    started = time.perf_counter()
    condition_ratio._fixed(game)  # timed apart: cached, so only the first pass would pay
    fixed, started = time.perf_counter() - started, time.perf_counter()
    for part in parts:
        series.append(condition_ratio.observe(
            game, part, ids, lambda t, base=seen_before: count(base + t)))
        seen_before += len(part)
    full = time.perf_counter() - started
    compared, count = 0, ticker(f"{game} 條件比對", total)
    longest = max(range(len(parts)), key=lambda i: len(parts[i]))
    size = len(parts[longest])
    sampled = {t for t in (size // 3, 2 * size // 3, size - 1) if t >= 0}
    wrong: Counter = Counter()
    for i, (part, got) in enumerate(zip(parts, series)):
        for t, draw in enumerate(part):
            count(compared)
            compared += 1
            past = Past(tuple(part[:t]), GAMES[game].n)
            for cid in ids:
                params, share = conditions[cid].params, got[cid].share[t]
                wrong[cid] += disagrees(cid, params, draw, past, got[cid].passed[t], share)
                if (cid in ("S06", "S07", "S14") and i == longest and t in sampled
                        and not past.lacking(cid, params)):
                    wrong[cid] += abs(share - plain_share(game, cid, params, past)) > 1e-12
    good = True
    for cid in ids:
        found = condition_ratio.assess(game, cid, [s[cid] for s in series])
        print(f"{game} {cid}: {'PASS' if not wrong[cid] else 'FAIL'}"
              f"  不符={wrong[cid]}  可判期數={found.triggers}  評級={found.rating}")
        good = good and not wrong[cid]
    return check_condition_increment(game, parts, ids, series, fixed, full) and good


S13_BLOCK = 100  # periods per item of S13


def s13_blocks(parts: list[list[Draw]]) -> list[tuple[int, int, int]]:
    """(segment, first period, one past the last) in the order the test reads them."""
    return [(i, at, min(at + S13_BLOCK, len(part))) for i, part in enumerate(parts)
            for at in range(0, max(len(part), 1), S13_BLOCK)]


def check_s13(game: str, parts: list[list[Draw]], number: int,
              carry: dict | None) -> tuple[bool, dict]:
    """One block of S13, going on from the totals of the block before."""
    blocks = s13_blocks(parts)
    i, start, end = blocks[number]
    part = parts[i]
    params = condition_ratio.request_for(game).conditions["S13"].params
    count = ticker(f"{game} S13 區塊 {number + 1}/{len(blocks)}", end - start)
    got = cooccurrence.observe(game, part[:end], lambda t: count(t - start), start)
    wrong = sum(disagrees("S13", params, part[t], Past(tuple(part[:t]), GAMES[game].n),
                          got.passed[t], got.share[t]) for t in range(start, end))
    if end > start and not math.isnan(got.share[end - 1]):  # pi against a full plain count
        past = Past(tuple(part[:end - 1]), GAMES[game].n)
        wrong += abs(got.share[end - 1] - plain_share(game, "S13", params, past)) > 1e-12
    running = condition_ratio.Running("S13", carry and carry["running"])
    running.add(game, condition_ratio.Series(got.passed[start:], got.share[start:]))
    total = (carry["wrong"] if carry else 0) + int(wrong)
    print(f"{game} S13 區塊 {number + 1}/{len(blocks)}: {'PASS' if not wrong else 'FAIL'}"
          f"  不符={wrong}")
    if number + 1 == len(blocks):
        found = running.finding()
        print(f"{game} S13: {'PASS' if not total else 'FAIL'}"
              f"  不符={total}  可判期數={found.triggers}  評級={found.rating}")
    return not wrong, {"running": running.kept(), "wrong": total}


def check_features(game: str, parts: list[list[Draw]]) -> bool:
    """S07 and S09 gaps at the end of every segment, against a plain reading."""
    wrong, numbers = 0, range(1, GAMES[game].n + 1)
    for part in filter(None, parts):  # no period, nothing to compare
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


def check_reverify(game: str, parts: list[list[Draw]]) -> bool:
    """A report, not a comparison: each registered re-verification over its later periods."""
    reviews = reverify.review(game, parts)
    for got in reviews:
        item = got.entry.item if isinstance(got.entry.item, str) else label(got.entry.item)
        print(f"{game} 重新驗證 j={got.j} {item}: 可判期數={got.finding.triggers}"
              f"  評級={got.finding.rating}（門檻 {reverify.threshold(got.j):g}）"
              + ("  已降級" if got.demoted else ""))
    if not reviews:
        print(f"{game} 重新驗證: 沒有登錄項目")
    return True


def code_digest() -> str:
    """Changes with any file the figures come from, so that old results are not reused."""
    files = sorted((ROOT / "src" / "lotto_studio").rglob("*.py"))
    files += [ROOT / "scripts" / "research_check.py", ROOT / "scripts" / "real_data_checks.py"]
    out = hashlib.sha256(np.__version__.encode())
    for path in files:
        out.update(path.relative_to(ROOT).as_posix().encode() + b"\0" + path.read_bytes())
    return out.hexdigest()


Job = Callable[[dict | None], tuple[bool, dict | None]]


def items(game: str, parts: list[list[Draw]], slow: bool) -> list[tuple[str, Job, str | None]]:
    """The work of one game as (name, job, name of the item it goes on from)."""
    out: list[tuple[str, Job, str | None]] = [
        ("規則", lambda _: (check(game, parts), None), None),
        ("條件", lambda _: (check_conditions(game, parts), None), None),
        ("遺漏與尾數", lambda _: (check_features(game, parts), None), None),
        ("重新驗證", lambda _: (check_reverify(game, parts), None), None)]
    if slow:
        total, before = len(s13_blocks(parts)), None
        for number in range(total):
            name = f"S13 {number + 1}/{total}"
            out.append((name, lambda carry, n=number: check_s13(game, parts, n, carry), before))
            before = name
    return out


def load_state(path: Path | None, code: str) -> dict:
    """Results of earlier runs of the same code; anything unreadable counts as none."""
    if path is None:
        return {}
    try:
        stored = json.loads(path.read_text("utf-8"))
        done = stored["done"] if stored["code"] == code else {}
        return {k: v for k, v in done.items()
                if isinstance(v["ok"], bool) and isinstance(v["text"], str)
                and isinstance(v["carry"], (dict, type(None)))}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def own_state(path: Path) -> bool:
    """True if nothing is there yet, or it is a file save_state wrote (any code version)."""
    try:
        if not path.exists():
            return True
        if not path.is_file():
            return False
        stored = json.loads(path.read_bytes().decode("utf-8"))
        return (set(stored) == {"code", "done"}
                and re.fullmatch("[0-9a-f]{64}", stored["code"]) is not None
                and all(set(v) == {"ok", "text", "carry"} for v in stored["done"].values()))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return False


def refusal(state: Path, data_dir: Path) -> str:
    """Why --state may not be written to; empty if it may."""
    if any(state.is_relative_to(folder) for folder in (ROOT, data_dir.resolve())):
        return "須放在資料目錄與程式資料夾之外"
    return "" if own_state(state) else "指到的不是本工具的狀態檔"


def save_state(path: Path | None, code: str, done: dict) -> None:
    if path is None:
        return
    body = json.dumps({"code": code, "done": done}, ensure_ascii=False)
    write_atomic(path, body.encode("utf-8"))  # a stop halfway leaves the earlier file whole


class Tee(io.StringIO):
    """Shows each line at once and keeps it for the state file."""

    def __init__(self, out) -> None:
        super().__init__()
        self.out = out

    def write(self, text: str) -> int:
        self.out.write(text)
        self.out.flush()
        return super().write(text)


class Failed(Exception):
    """An item raised; carries its title, so the report says which."""


def run(work: list[tuple[str, str, Job, str | None]], state: Path | None,
        minutes: float | None) -> tuple[int, int, bool]:
    """Items as (key, title, job, key it goes on from). Returns how many are finished, how
    many disagree, and whether the run stopped early."""
    code, started = code_digest(), time.monotonic()
    done = load_state(state, code)
    finished = bad = 0
    stopped = False
    for number, (key, title, job, after) in enumerate(work, 1):
        if key in done:
            print(done[key]["text"], end="", flush=True)
            print(f"  （{title} 沿用先前同版本、同資料的結果）", file=sys.stderr, flush=True)
            ok = done[key]["ok"]
        elif stopped or (minutes is not None and time.monotonic() - started >= minutes * 60):
            stopped = True
            continue
        else:
            print(f"[{number}/{len(work)}] {title} 開始（已用 {time.monotonic() - started:.0f} 秒）",
                  file=sys.stderr, flush=True)
            kept = Tee(sys.stdout)
            try:
                with contextlib.redirect_stdout(kept):
                    ok, carry = job(done[after]["carry"] if after else None)
            except KeyboardInterrupt:
                stopped = True
                continue
            except Exception as exc:
                raise Failed(title) from exc
            ok = bool(ok)
            done[key] = {"ok": ok, "text": kept.getvalue(), "carry": carry}
            save_state(state, code, done)
        finished += 1
        bad += not ok
    return finished, bad, stopped


def verdict(finished: int, total: int, bad: int, stopped: bool, slow: bool,
            without: Sequence[str]) -> tuple[str, int]:
    """The closing line and exit code once something was to be compared; ``without`` names
    the games that had no data, with which it is never a full pass (T-145)."""
    left = total - finished
    line = (f"總結：完成 {finished}/{total} 項，不符 {bad} 項"
            + ("" if slow else "；S13 未核對，不是全量結果")
            + (f"；尚有 {left} 項未完成，以同一指令再執行會續跑" if left else "")
            + (f"；未全部核對（{'、'.join(without)} 沒有資料）" if without else ""))
    return line, 1 if bad else 4 if left or stopped else 3 if without else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--slow", action="store_true")
    parser.add_argument("--state", type=Path)
    parser.add_argument("--minutes", type=float)
    args = parser.parse_args(argv)
    seen, work, game, without = 0, [], "", []
    try:
        if args.state is not None:
            args.state = args.state.resolve()
            why = refusal(args.state, args.data_dir)
            if why:
                print(f"拒絕執行：--state {why}；未改動任何檔案，請改用另一個檔名。")
                return 2
        for game in GAMES:
            path = args.data_dir / "observations" / f"draws_{game}.csv"
            if not path.is_file():
                print(f"{game}: 沒有資料檔", flush=True)
                without.append(game)
                continue
            content = path.read_bytes()
            data = hashlib.sha256(content).hexdigest()
            # a header alone is no data, not a failure to run
            parts = verified(content)[0] if len(content.splitlines()) > 1 else []
            if not any(parts):
                print(f"{game}: 沒有已驗證的連續區段", flush=True)
                without.append(game)
                continue
            seen += sum(map(len, parts))
            work += [(f"{game}:{data}:{name}", f"{game} {name}", job,
                      after and f"{game}:{data}:{after}")
                     for name, job, after in items(game, parts, args.slow)]
        if not seen:
            return 3
        work.sort(key=lambda item: " S13 " in item[1])  # both games' quick items first
        finished, bad, stopped = run(work, args.state, args.minutes)
    except Failed as exc:  # a message or a traceback could quote a row: the kind only
        print(f"{exc}: 無法核對（{type(exc.__cause__).__name__}）", flush=True)
        return 2
    except Exception as exc:
        print(f"{game}: 無法核對（{type(exc).__name__}）", flush=True)
        return 2
    line, code = verdict(finished, len(work), bad, stopped, args.slow, without)
    print(line, flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())

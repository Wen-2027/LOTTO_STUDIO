"""No look-ahead, read from the source of the back-test (D-089). No draw record is built.

These are STATIC checks of code structure. walk.py: the strategy is handed ``segment[:t]``
and the identifier of t, and EngineStrategy builds its history from that argument only.
exclusion.py, condition_ratio.py and cooccurrence.py (T-211): the statements that keep row t
of a mask or a series to the draws before t are still the ones reviewed, so any change to
them has to be read again. The same holds (T-222) for walk.py's judgement of one period, second
area or special number and prize rank included, and for the date order a segment must be in.
Nothing is run here and a leak through any other channel is not seen, so this does not replace
the run-time checks registered as unverified under D-089.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

BACKTEST = Path(__file__).resolve().parents[2] / "src/lotto_studio/backtest"
SOURCE, EXCLUSION, CONDITIONS, COOCCURRENCE = (
    (BACKTEST / f"{name}.py").read_text("utf-8")
    for name in ("walk", "exclusion", "condition_ratio", "cooccurrence"))


def node(tree: ast.AST, kind: type, name: str) -> ast.AST:
    return next(n for n in ast.walk(tree) if isinstance(n, kind) and n.name == name)


def names(tree: ast.AST, name: str, store: bool = False) -> list[ast.Name]:
    return [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == name
            and (not store or isinstance(n.ctx, ast.Store))]


def problems(source: str) -> list[str]:
    tree, out = ast.parse(source), []
    walk = node(tree, ast.FunctionDef, "walk_forward")
    loops = [n for n in ast.walk(walk) if isinstance(n, ast.For)
             and ast.unparse(n.iter) == "range(warmup, stop)" and ast.unparse(n.target) == "t"]
    if len(loops) != 1:
        return ["the walk is not one loop over range(warmup, stop)"]
    loop = loops[0]
    calls = [n for n in ast.walk(walk) if isinstance(n, ast.Call)
             and ast.unparse(n.func) == "strategy"]
    if [ast.unparse(c) for c in calls] != ["strategy(segment[:t], draw.period)"] \
            or calls[0] not in list(ast.walk(loop)):
        out.append("the strategy is not called once with (segment[:t], draw.period)")
    # any other mention of the strategy only reads its two logs
    reads = [ast.unparse(n) for n in ast.walk(walk) if isinstance(n, ast.Call)
             and ast.unparse(n.func) == "getattr" and ast.unparse(n.args[0]) == "strategy"]
    if reads != [f"getattr(strategy, '{x}', ())" for x in ("time_limited", "refine_limited")] \
            or len(names(walk, "strategy")) != len(calls) + len(reads):
        out.append("the strategy is used in another way")
    if ast.unparse(loop.body[0]) != "draw = segment[t]" or names(loop, "segment", True) \
            or len(names(loop, "t", True)) != 1 or len(names(loop, "draw", True)) != 1:
        out.append("t, draw or segment is bound anew inside the loop")
    if [ast.unparse(n) for n in ast.walk(walk) if isinstance(n, ast.Assign)
            and "segment" in [ast.unparse(x) for x in n.targets]] != ["segment = tuple(segment)"]:
        out.append("segment is replaced")

    call = node(node(tree, ast.ClassDef, "EngineStrategy"), ast.FunctionDef, "__call__")
    if [a.arg for a in call.args.args] != ["self", "past", "period"] or call.args.vararg \
            or call.args.kwarg or call.args.kwonlyargs:
        out.append("EngineStrategy takes more than the past and the period")
    history = [ast.unparse(v) for n in ast.walk(call) if isinstance(n, ast.Dict)
               for k, v in zip(n.keys, n.values) if k is not None
               and ast.unparse(k) == "'history'"]
    if history != ["[{'period': d.period, 'date': d.date, 'main': list(d.main), "
                   "'extra': d.extra} for d in past]"]:
        out.append("the history is not built from the past argument alone")
    allowed = {"self", "past", "period", "response", "generate", "period_seed", "list", "d",
               "Status", "ValueError", "EARLIER_STAGE_UNCHECKED"}
    extra = {n.id for part in call.body for n in ast.walk(part)
             if isinstance(n, ast.Name)} - allowed
    if extra:
        out.append(f"EngineStrategy reads {sorted(extra)}")
    return out


def plain(code: str) -> str:
    """One statement as ast writes it, so layout and comments do not count."""
    return ast.unparse(ast.parse(code))


def statements(part: list[ast.stmt]) -> list[str]:
    return [ast.unparse(s) for s in part
            if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]


# The whole body of each function that turns the draws into "known before t".
HELPERS = {
    "appearances": (
        "seen = np.zeros((len(segment), GAMES[game].n), dtype=bool)",
        "if segment:\n"
        "    rows = np.arange(len(segment))[:, None]\n"
        "    seen[rows, np.array([d.main for d in segment]) - 1] = True",
        "return seen"),
    "_before": ("out = np.full_like(table, fill)", "out[1:] = table[:-1]", "return out"),
    "_last": ("rows = np.where(mask, np.arange(len(mask))[:, None], -1)",
              "return np.maximum.accumulate(rows, axis=0)"),
    "_count": (
        "total = np.vstack([np.zeros((1, seen.shape[1]), dtype=np.int64),"
        " np.cumsum(seen, axis=0, dtype=np.int64)])",
        "ends = np.arange(len(seen))",
        "return total[ends] - total[np.maximum(ends - window, 0)]"),
    "_gap": ("index = np.arange(len(seen))[:, None]",
             "return index - 1 - _before(_last(seen), -1)"),
    "_top": (
        "count, gap = _count(seen, window), _gap(seen)",
        "number = np.broadcast_to(np.arange(seen.shape[1]), seen.shape)",
        "order = np.lexsort((number, gap, -count), axis=-1)",
        "mask = np.zeros(seen.shape, dtype=bool)",
        "np.put_along_axis(mask, order[:, :top], True, axis=-1)",
        "return mask"),
    "never_seen": ("return _before(_last(appearances(game, segment)), -1) < 0",),
}
# `excluded`: around the choice of the rule (None stands for it), then each rule.
AROUND = (
    "seen = appearances(game, segment)",
    "if upcoming:\n    seen = np.vstack([seen, np.zeros((1, seen.shape[1]), dtype=bool)])",
    "periods, n = seen.shape",
    "code, args, need = rule.code, rule.args, 1",
    "if periods == 0:\n    return seen",
    None,
    "mask[:min(need, periods)] = False",
    "return mask")
BRANCHES = {
    "X01": ("need = int(args[0])", "run = np.arange(periods)[:, None] - _last(~seen)",
            "mask = _before(run) >= need"),
    "X02": ("need = int(args[0])", "mask = _count(seen, need) >= args[1]"),
    "X03": ("mask = _before(seen)",),
    "X04": ("previous = _before(seen)", "mask = np.zeros_like(previous)",
            "for step in range(1, int(args[0]) + 1):\n"
            "    mask[:, step:] |= previous[:, :-step]\n"
            "    mask[:, :-step] |= previous[:, step:]",
            "mask &= ~previous"),
    "X05": ("need = int(args[0])", "mask = _top(seen, need, int(args[1]))"),
    "X06": ("mask = _gap(seen) >= tail_gap(game, args[0])",),
    "X07": ("need = int(args[0])", "mask = _gap(seen) >= need"),
    "X09": ("if game != 'L':\n    raise ValueError('X09 applies to 大樂透 only')",
            "mask = np.zeros_like(seen)",
            "for t in range(1, periods):\n"
            "    extra = segment[t - 1].extra\n"
            "    if extra is not None:\n"
            "        mask[t, extra - 1] = True"),
    "X10": ("need = max(X10_WINDOWS)",
            "mask = sum(_top(seen, w, X10_TOP).astype(np.int8) for w in X10_WINDOWS)"
            " >= args[0]"),
}


def mask_problems(source: str) -> list[str]:
    tree = ast.parse(source)
    out = [f"{name} is changed" for name, wanted in HELPERS.items()
           if statements(node(tree, ast.FunctionDef, name).body) != [plain(x) for x in wanted]]
    body = node(tree, ast.FunctionDef, "excluded").body
    chains = [s for s in body if isinstance(s, ast.If)
              and ast.unparse(s.test) == "code == 'X01'"]
    if len(chains) != 1:
        return out + ["the rules are not one chain of branches"]
    around = [None if s == ast.unparse(chains[0]) else s for s in statements(body)]
    if around != [None if x is None else plain(x) for x in AROUND]:
        out.append("excluded is changed outside the rules")
    branches, chain = {}, chains[0]
    while isinstance(chain, ast.If):
        branches[ast.unparse(chain.test)] = statements(chain.body)
        rest = chain.orelse
        chain = rest[0] if len(rest) == 1 else None
    wanted = {f"code == '{code}'": [plain(x) for x in lines]
              for code, lines in BRANCHES.items()}
    out += [f"the branch {test} is changed" for test in sorted(set(branches) | set(wanted))
            if branches.get(test) != wanted.get(test)]
    if statements(rest) != [plain("raise ValueError(f'unknown rule {code}')")]:
        out.append("the chain ends in another way")
    return out


def reads(function: ast.AST, name: str) -> list[str]:
    """Each place the name is read, as the expression around it."""
    around = {child: parent for parent in ast.walk(function)
              for child in ast.iter_child_nodes(parent)}
    return sorted(ast.unparse(around[n]) for n in names(function, name)
                  if isinstance(n.ctx, ast.Load))


def series_problems(source: str, wanted: dict[str, list[str]]) -> list[str]:
    """`observe`: the history of period t is history[:t]; ``wanted`` names every read."""
    observe, out = node(ast.parse(source), ast.FunctionDef, "observe"), []
    loops = [n for n in ast.walk(observe) if isinstance(n, ast.For)
             and ast.unparse(n.iter) == "enumerate(history[start:], start)"]
    if len(loops) != 1 or ast.unparse(loops[0].target) != plain("t, draw"):
        return ["the periods are not one loop over history[start:]"]
    out += [f"{name} is read as {got}" for name, expected in wanted.items()
            if (got := reads(observe, name)) != sorted(plain(x) for x in expected)]
    bound = [ast.unparse(n) for n in ast.walk(observe) if isinstance(n, ast.Assign)
             and {"history", "now"} & {ast.unparse(x) for x in n.targets}]
    if bound != [plain("history = tuple(segment)"),
                 plain("now = replace(request, history=history[:t])")]:
        out.append("history or now is bound in another way")
    if any(len(names(observe, x, True)) != 1 for x in ("history", "now", "t", "draw")):
        out.append("history, now, t or draw is bound anew")
    return out


SERIES = {  # draw is the outcome being judged: only its numbers are read
    CONDITIONS: {"segment": ["len(segment)", "tuple(segment)"],
                 "history": ["history[start:]", "history[:t]"],
                 "draw": ["draw.main", "draw.main"]},
    COOCCURRENCE: {"segment": ["tuple(segment)"],
                   "history": ["len(history)", "len(history)", "history[start:]",
                               "history[:t]"],
                   "draw": ["draw.main"]},
}


# The whole of _check_segment, and the loop of walk_forward from the hits to the result.
SEGMENT_CHECK = (
    "spec = GAMES[game]",
    "previous = ''",
    "for draw in segment:\n"
    "    if not (isinstance(draw, Draw) and len(set(draw.main)) == PICK == len(draw.main)\n"
    "            and all(1 <= x <= spec.n for x in draw.main)\n"
    "            and (draw.extra is None or 1 <= draw.extra <= spec.extra_n)):\n"
    "        raise ValueError('segment must hold parsed draws of this game')\n"
    "    if draw.date <= previous:\n"
    "        raise ValueError('segment must be in increasing date order')\n"
    "    previous = draw.date",
    "if len({d.period for d in segment}) != len(segment):\n"
    "    raise ValueError('segment repeats a period')")
JUDGEMENT = (
    "mains = np.array([t_.main for t_ in tickets], dtype=np.int64)"
    ".reshape(len(tickets), PICK)",
    "hits = np.isin(mains, draw.main).sum(axis=1)",
    "table = resolve(game, draw.period)",
    "extra = ranks = None",
    "if draw.extra is not None:\n"
    "    extra = ((mains == draw.extra).any(axis=1) if game == 'L'\n"
    "             else np.array([t_.second == draw.extra for t_ in tickets], dtype=bool))\n"
    "    if table is not None:\n"
    "        ranks = tuple(table.ranks()[hits, extra.astype(int)].tolist())",
    "result.periods.append(PeriodResult(draw.period, draw.date, tickets, tuple(hits.tolist()),\n"
    "    None if extra is None else tuple(extra.tolist()), ranks, table, len(limited) > logged,\n"
    "    len(unrefined) > logged_refine))")


def judge_problems(source: str) -> list[str]:
    tree, out = ast.parse(source), []
    check = node(tree, ast.FunctionDef, "_check_segment")
    if statements(check.body) != [plain(x) for x in SEGMENT_CHECK]:
        out.append("_check_segment is changed")
    body = node(tree, ast.FunctionDef, "walk_forward").body
    top = statements(body)
    loops = [i for i, s in enumerate(top) if s.startswith("for t in range(warmup, stop):")]
    called = plain("_check_segment(game, segment)")
    if len(loops) != 1 or called not in top[:loops[0]]:
        return out + ["the segment is not checked before the walk"]
    loop = next(s for s in body if isinstance(s, ast.For) and ast.unparse(s.target) == "t")
    if statements(loop.body)[-len(JUDGEMENT):] != [plain(x) for x in JUDGEMENT]:
        out.append("a period is judged in another way")
    return out


class NoLookAheadTest(unittest.TestCase):
    def test_the_strategy_is_handed_the_past_only(self) -> None:
        self.assertEqual(problems(SOURCE), [])

    def test_a_period_is_judged_and_a_segment_ordered_as_reviewed(self) -> None:
        self.assertEqual(judge_problems(SOURCE), [])

    def test_the_judgement_check_notices_a_changed_source(self) -> None:
        dated = ("        if draw.date <= previous:\n"
                 '            raise ValueError("segment must be in increasing date order")\n')
        for old, new in (
                ("t_.second == draw.extra", "t_.second != draw.extra"),
                ('if game == "L"\n', "if game in GAMES\n"),
                (dated, ""),
                ("draw.date <= previous", "draw.date < previous"),
                ("    _check_segment(game, segment)\n", ""),
                ("extra.astype(int)]", "extra.astype(int) * 0]")):
            with self.subTest(old=old, new=new):
                self.assertEqual(SOURCE.count(old), 1)
                self.assertTrue(judge_problems(SOURCE.replace(old, new)))

    def test_every_rule_mask_looks_at_the_past_only(self) -> None:
        self.assertEqual(mask_problems(EXCLUSION), [])

    def test_every_series_looks_at_the_past_only(self) -> None:
        for source, wanted in SERIES.items():
            self.assertEqual(series_problems(source, wanted), [])

    def test_the_mask_check_notices_a_look_ahead(self) -> None:
        for old, new in (
                ("ends = np.arange(len(seen))", "ends = np.arange(len(seen)) + 1"),
                ("index - 1 - _before(_last(seen), -1)", "index - _last(seen)"),
                ("mask = _before(run) >= need", "mask = run >= need"),
                ("mask = _before(seen)\n", "mask = seen.copy()\n"),
                ("previous = _before(seen)", "previous = seen"),
                ("segment[t - 1].extra", "segment[t].extra"),
                ("out[1:] = table[:-1]", "out[:] = table")):
            with self.subTest(new=new):
                self.assertIn(old, EXCLUSION)
                self.assertTrue(mask_problems(EXCLUSION.replace(old, new)))

    def test_the_series_check_notices_a_look_ahead(self) -> None:
        for source, wanted in SERIES.items():
            for new in ("history=history[:t + 1]", "history=history"):
                with self.subTest(new=new):
                    self.assertIn("history=history[:t]", source)
                    changed = source.replace("history=history[:t]", new)
                    self.assertTrue(series_problems(changed, wanted))

    def test_the_check_notices_a_changed_source(self) -> None:
        for old, new in (("strategy(segment[:t], draw.period)",
                          "strategy(segment[:t + 1], draw.period)"),
                         ("strategy(segment[:t], draw.period)", "strategy(segment, draw.period)"),
                         ("for d in past]", "for d in self.kept]"),
                         ("draw = segment[t]\n", "draw = segment[t]\n        t = stop\n")):
            with self.subTest(new=new):
                self.assertIn(old, SOURCE)
                self.assertTrue(problems(SOURCE.replace(old, new)))


if __name__ == "__main__":
    unittest.main()

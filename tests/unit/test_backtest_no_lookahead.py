"""No look-ahead, read from the source of walk.py (D-089). No draw record is built.

This is a STATIC check of code structure: the strategy is handed ``segment[:t]`` and the
identifier of t, and EngineStrategy builds its history from that argument only. It does not
run a back-test and cannot see a leak through any other channel, so it does not replace the
run-time checks registered as unverified under D-089.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

SOURCE = (Path(__file__).resolve().parents[2]
          / "src/lotto_studio/backtest/walk.py").read_text("utf-8")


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


class NoLookAheadTest(unittest.TestCase):
    def test_the_strategy_is_handed_the_past_only(self) -> None:
        self.assertEqual(problems(SOURCE), [])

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

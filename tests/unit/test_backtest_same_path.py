"""T-106: the batched long back-test and the single-run one take the same walk (D-089).

STATIC check of code structure; no draw record is built and no back-test runs. It shows that
both ways of the page call walk_forward one period at a time with the same arguments, a
strategy made by the same function, and the same assessment, and that nothing a period's
tickets depend on is carried from one period to the next (a batch makes a new strategy, one
run keeps its own). It does not show that real periods give equal results, which stays
unverified, and a period stopped by a time limit is not reproducible either way.

Covered elsewhere: the strategy sees segment[:t] only (test_backtest_no_lookahead), the
batches take every period once and in order (test_backtest_resumable), kept filter bitmaps
change no answer (test_engine_shared_bitmaps).
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "src/lotto_studio"
SOURCES = {name: (ROOT / path).read_text("utf-8") for name, path in (
    ("view", "ui/backtest_view.py"), ("resumable", "backtest/resumable.py"),
    ("walk", "backtest/walk.py"), ("data", "ui/local_data.py"))}


def top(tree: ast.Module) -> dict[str, ast.AST]:
    """Module-level functions and classes, and the methods as Class.method."""
    out: dict[str, ast.AST] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            out[node.name] = node
        if isinstance(node, ast.ClassDef):
            out.update((f"{node.name}.{f.name}", f) for f in node.body
                       if isinstance(f, ast.FunctionDef))
    return out


def calls(tree: ast.Module, name: str) -> list[tuple[str, str]]:
    """(module-level statement it stands in, the call as written) for every call of `name`."""
    return [(getattr(part, "name", "<module>"), ast.unparse(n)) for part in tree.body
            for n in ast.walk(part) if isinstance(n, ast.Call) and ast.unparse(n.func) == name]


def statements(tree: ast.AST) -> list[str]:
    return [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.stmt)]


def bound(tree: ast.AST, name: str) -> list[str]:
    """Every statement that gives `name` a value by assignment."""
    return [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.stmt)
            and any(isinstance(x, ast.Name) and x.id == name and isinstance(x.ctx, ast.Store)
                    for t in getattr(n, "targets", [getattr(n, "target", None)])
                    if t is not None for x in ast.walk(t))]


def period_writes(tree: ast.AST) -> list[str]:
    """Every change of some object's judged periods."""
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                and isinstance(n.func.value, ast.Attribute) and n.func.value.attr == "periods":
            out.append(ast.unparse(n))
        elif isinstance(n, (ast.Assign, ast.AugAssign, ast.Delete)):
            targets = getattr(n, "targets", [getattr(n, "target", None)])
            if any(isinstance(x, ast.Attribute) and x.attr == "periods"
                   for t in targets for x in ast.walk(t)):
                out.append(ast.unparse(n))
    return out


def view_problems(source: str) -> list[str]:
    tree, out = ast.parse(source), []
    parts = top(tree)

    def expect(what: str, got: object, want: object) -> None:
        if got != want:
            out.append(f"{what}: {got}")

    # one walk_forward, the backtest module's own, under its own name only
    imports = [(n.module, n.level, a.asname) for n in ast.walk(tree)
               if isinstance(n, ast.ImportFrom) for a in n.names
               if (a.asname or a.name) == "walk_forward"]
    expect("walk_forward import", imports, [("backtest", 2, None)])
    loads = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == "walk_forward"]
    expect("walk_forward mentions", len(loads), 2)
    expect("walk_forward calls", calls(tree, "walk_forward"), [
        ("_walk", "walk_forward(game, draws, strategy, warmup=t, stop=t + 1)"),
        ("_batch", "walk_forward(run_.game, draws, strategy, warmup=t, stop=t + 1)")])
    # one place makes a strategy, both ways use it
    for maker in ("EngineStrategy", "random_strategy"):
        expect(maker, [where for where, _ in calls(tree, maker)], ["_strategy"])
    expect("_strategy", calls(tree, "_strategy"), [
        ("run", "_strategy(name, settings)"),
        ("_batch", "_strategy(run_.strategy, run_.settings)")])
    for where, made in (("run", "strategy = _strategy(name, settings)"),
                        ("_batch", "strategy = _strategy(run_.strategy, run_.settings)")):
        expect(f"{where} strategy", bound(parts[where], "strategy"), [made])
    # the range and the records
    expect("_walk calls", calls(tree, "_walk"), [
        ("run", "_walk(settings['game'], draws, strategy, warmup, stop)")])
    loops = [(ast.unparse(n.target), ast.unparse(n.iter)) for n in ast.walk(parts["_walk"])
             if isinstance(n, ast.For)]
    expect("_walk loop", loops, [("t", "range(warmup, stop)")])
    expect("periods changed", period_writes(tree), ["result.periods.extend(part.periods)"])
    judge = [n for n in ast.walk(parts["_batch"]) if isinstance(n, ast.FunctionDef)
             and n.name == "judge"]
    returns = [ast.unparse(n.value.elts[0]) for f in judge for n in ast.walk(f)
               if isinstance(n, ast.Return) and isinstance(n.value, ast.Tuple)]
    expect("judge returns", returns, ["part.periods"])
    expect("run_batch", [ast.unparse(n.args[1]) for n in ast.walk(parts["_batch"])
                         if isinstance(n, ast.Call)
                         and ast.unparse(n.func) == "resumable.run_batch"], ["judge"])
    # the same inputs reach both ways
    body, long = parts["_body"], parts["_long"]
    expect("settings", bound(body, "settings"), ["settings = _settings(game, name)"])
    expect("_long", calls(tree, "_long"),
           [("_body", "_long(game, data, name, settings, left, right)")])
    expect("run", calls(tree, "run"),
           [("_body", "run(data.draws, name, settings, warmup, stop)")])
    expect("LongRun", calls(tree, "resumable.LongRun"), [(
        "_long", "resumable.LongRun(game, name, settings, *span, data.history_hash, "
                 "(periods[0], periods[-1]), start=True)")])
    expect("periods", bound(long, "periods"), ["periods = [d.period for d in data.draws]"])
    expect("_locked", calls(tree, "_locked"), [(
        "_body", "_locked([d.period for d in data.draws], data.draws, unfinished, left, right)")])
    expect("_batch", calls(tree, "_batch"), [("_locked", "_batch(current, draws)")])
    # one assessment
    expect("_outcome", calls(tree, "_outcome"), [
        ("run", "_outcome(name, settings, result, stop - warmup, "
                "dict(getattr(strategy, 'statuses', {})))"),
        ("_long_state", "_outcome(current.strategy, current.settings, current.backtest(), "
                        "current.total, dict(current.statuses))")])
    expect("assess", [where for where, _ in calls(tree, "assess")], ["_outcome"])
    for name in ("exact_baseline", "compare", "report"):
        expect(name, [where for where, _ in calls(tree, name)], ["assess"])
    return out


def resumable_problems(source: str) -> list[str]:
    """The batch module keeps what `judge` gives and judges nothing itself."""
    tree, out = ast.parse(source), []
    parts = top(tree)
    taken = sorted(a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
                   and n.module == "walk" for a in n.names)
    if taken != ["Backtest", "PeriodResult"]:
        out.append(f"taken from walk: {taken}")
    mentioned = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} \
        | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    if mentioned & {"walk_forward", "EngineStrategy", "random_strategy"}:
        out.append("it judges periods itself")
    if period_writes(tree) != ["run.periods.extend(periods)"]:
        out.append(f"periods changed: {period_writes(tree)}")
    batch = parts["run_batch"]
    if bound(batch, "at") != ["at = run.done"] \
            or calls(tree, "judge") != [("run_batch", "judge(run.warmup + at)")] \
            or "periods, statuses = judge(run.warmup + at)" not in statements(batch):
        out.append("a batch does not judge the next period of the range")
    if "return Backtest(self.game, self.history_hash, self.segment, self.warmup, " \
            "list(self.periods))" not in statements(parts["LongRun.backtest"]):
        out.append("the finished walk is not put together from the kept periods")
    return out


def walk_problems(source: str) -> list[str]:
    """One call for [warmup, stop) equals one call per period."""
    tree, out = ast.parse(source), []
    parts = top(tree)
    walk = parts["walk_forward"]
    at = next(i for i, n in enumerate(walk.body) if isinstance(n, ast.For))
    loop = walk.body[at]
    if ast.unparse(loop.iter) != "range(warmup, stop)" or loop.orelse:
        out.append("not one loop over range(warmup, stop)")
    before = {a.arg for a in walk.args.args + walk.args.kwonlyargs} \
        | {x.id for part in walk.body[:at] for x in ast.walk(part)
           if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)}
    inner = [n for part in loop.body for n in ast.walk(part)]
    names = [n for n in inner if isinstance(n, ast.Name)]
    if {n.id for n in names} & {"warmup", "stop"}:
        out.append("a period depends on the range")
    carried = sorted({n.id for n in names if isinstance(n.ctx, ast.Store)} & before)
    if carried:
        out.append(f"carried between periods: {carried}")
    changed = [ast.unparse(n.func) for n in inner if isinstance(n, ast.Call)
               and isinstance(n.func, ast.Attribute)
               and ast.unparse(n.func).split(".")[0] in before]
    stored = [ast.unparse(n) for n in inner if isinstance(n, (ast.Attribute, ast.Subscript))
              and isinstance(n.ctx, ast.Store)]
    if changed != ["result.periods.append"] or stored \
            or any(isinstance(n, ast.AugAssign) for n in inner):
        out.append(f"a period changes something kept: {changed + stored}")
    if "result = Backtest(game, history_hash(segment), (segment[0].period, " \
            "segment[-1].period), warmup)" not in statements(walk):
        out.append("the result is put together another way")

    # EngineStrategy: nothing it keeps reaches the next period's tickets
    call = parts["EngineStrategy.__call__"]
    parent = {child: node for node in ast.walk(call) for child in ast.iter_child_nodes(node)}
    uses = []
    for n in ast.walk(call):
        if isinstance(n, ast.Name) and n.id == "self":
            attribute = parent[n]
            above = parent[attribute]
            how = "**" if isinstance(above, ast.Dict) \
                and above.keys[above.values.index(attribute)] is None else ast.unparse(above)
            uses.append((ast.unparse(attribute), how))
    if sorted(uses) != [
            ("self._bitmaps", "shared_bitmaps=self._bitmaps"),
            ("self.last", "self.last = response"),
            ("self.refine_limited", "self.refine_limited.append"),
            ("self.settings", "**"),
            ("self.settings", "self.settings['seed']"),
            ("self.statuses", "self.statuses[response.status.value]"),
            ("self.time_limited", "self.time_limited.append")]:
        out.append(f"EngineStrategy uses what it keeps otherwise: {sorted(uses)}")

    # random_strategy: a fresh generator from (seed, period), nothing kept, no draw read
    control = next(n for n in parts["random_strategy"].body
                   if isinstance(n, ast.FunctionDef) and n.name == "strategy")
    kept = {"game", "m", "seed", "h4_disjoint", "h6_second_disjoint", "spec", "strategy"}
    nodes = list(ast.walk(control))
    if ast.unparse(control.body[0]) != "rng = np.random.default_rng(period_seed(seed, period))" \
            or any(isinstance(n, (ast.Nonlocal, ast.Global)) for n in nodes) \
            or any(isinstance(n, ast.Name) and (n.id == "past" or (
                n.id in kept and isinstance(n.ctx, ast.Store))) for n in nodes) \
            or any(isinstance(n, ast.Attribute) and ast.unparse(n).split(".")[0] in kept
                   and ast.unparse(n) not in ("spec.n", "spec.second_n") for n in nodes) \
            or any(isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Store) for n in nodes):
        out.append("the control strategy keeps or reads more than (seed, period)")
    return out


def data_problems(source: str) -> list[str]:
    """The long run is given data.history_hash; walk_forward hashes data.draws itself."""
    words = {k.arg: ast.unparse(k.value) for n in ast.walk(ast.parse(source))
             if isinstance(n, ast.Call) and ast.unparse(n.func) == "LocalData"
             for k in n.keywords if k.arg in ("draws", "history_hash")}
    want = {"draws": "parsed.history", "history_hash": "history_hash(parsed.history)"}
    return [] if words == want else [f"page data: {words}"]


CHECKS = {"view": view_problems, "resumable": resumable_problems,
          "walk": walk_problems, "data": data_problems}

# (source, text there, text that breaks the sameness)
BROKEN = (
    ("view", "walk_forward(run_.game, draws, strategy, warmup=t, stop=t + 1)",
     "walk_forward(run_.game, draws[:t + 1], strategy, warmup=t, stop=t + 1)"),
    ("view", "walk_forward(game, draws, strategy, warmup=t, stop=t + 1)",
     "walk_forward(game, draws, strategy, warmup=t, stop=t + 1, resolve=None)"),
    ("view", "strategy = _strategy(run_.strategy, run_.settings)",
     "strategy = EngineStrategy(run_.settings)"),
    ("view", "current.settings, current.backtest()", "settings, current.backtest()"),
    ("view", "return part.periods, ", "return part.periods[:1], "),
    ("view", "_batch(current, draws)", "_batch(current, draws[1:])"),
    ("view", "        done = t + 1 - warmup\n",
     "        done = t + 1 - warmup\n        result.periods.sort()\n"),
    ("resumable", "judge(run.warmup + at)", "judge(at)"),
    ("resumable", "run.periods.extend(periods)", "run.periods.extend(periods[:1])"),
    ("resumable", "self.segment, self.warmup,", "self.segment, 0,"),
    ("walk", "tickets = tuple(strategy(segment[:t], draw.period))",
     "tickets = tuple(strategy(segment[:t], draw.period))\n        warmup = t"),
    ("walk", "    for t in range(warmup, stop):\n",
     "    seen = []\n    for t in range(warmup, stop):\n        seen.append(t)\n"),
    ("walk", '"seed": period_seed(self.settings["seed"], period),',
     '"seed": period_seed(self.settings["seed"] + len(self.statuses), period),'),
    ("walk", "        self.last = response\n",
     "        self.last = response\n        self.settings = {}\n"),
    ("walk", "rng = np.random.default_rng(period_seed(seed, period))",
     "rng = np.random.default_rng(period_seed(seed, str(len(past))))"),
    ("data", "history_hash=history_hash(parsed.history)",
     "history_hash=history_hash(parsed.history[1:])"),
)


class SamePathTest(unittest.TestCase):
    def test_both_ways_take_the_same_walk(self) -> None:
        for name, check in CHECKS.items():
            with self.subTest(source=name):
                self.assertEqual(check(SOURCES[name]), [])

    def test_the_check_notices_a_changed_source(self) -> None:
        for name, old, new in BROKEN:
            with self.subTest(source=name, new=new):
                self.assertEqual(SOURCES[name].count(old), 1)
                self.assertTrue(CHECKS[name](SOURCES[name].replace(old, new)))


if __name__ == "__main__":
    unittest.main()

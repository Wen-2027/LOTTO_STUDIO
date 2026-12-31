"""Technical-debt baseline of the tracked Python outside tests/. It reports and never judges:
the exit code is 0 whatever it finds, and no gate runs it (L-A00 8209865641).

  debt_baseline.py [ROOT]   ROOT: another checkout, to measure its commit the same way

Duplicates: runs of 8 and of 5 equal lines found in two or more files, after dropping blank
lines and whole-line comments and stripping the rest (docstrings stay).
Complexity: a proxy, not McCabe: 1 + branches, extra boolean operands, comprehensions and
their conditions; a function also counts the functions written inside it.
Import cycles: between the measured modules only; once for what runs when a module is
imported, once more with imports inside functions and under TYPE_CHECKING.
"""
from __future__ import annotations

import ast
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

import check_repo

WINDOWS = (8, 5)
SHOWN, HIGH = 20, 20  # functions listed; the score counted as high
BRANCHES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.Assert)
DEFINED = (ast.FunctionDef, ast.AsyncFunctionDef)
Lines = list[tuple[int, str]]
Graph = dict[str, set[str]]


def python_files(root: Path) -> list[str]:
    names = (path.relative_to(root).as_posix() for path in check_repo.tracked_files(root))
    return sorted(n for n in names if n.endswith(".py") and not n.startswith("tests/"))


def code_lines(text: str) -> Lines:
    """(line number, stripped line) of what is neither blank nor a whole-line comment."""
    numbered = ((number, line.strip()) for number, line in enumerate(text.split("\n"), 1))
    return [(number, line) for number, line in numbered if line and not line.startswith("#")]


def duplicates(files: Mapping[str, Lines], window: int) -> tuple[int, list, set]:
    """(windows seen in two or more files, the longest blocks they join into as
    (length, ((file, first index), …)), every (file, index) a window covers)."""
    seen: dict[tuple[str, ...], list[tuple[str, int]]] = {}
    for name in sorted(files):
        lines = [line for _, line in files[name]]
        for at in range(len(lines) - window + 1):
            seen.setdefault(tuple(lines[at:at + window]), []).append((name, at))
    shared = {tuple(places) for places in seen.values() if len({n for n, _ in places}) > 1}

    def moved(places: tuple[tuple[str, int], ...], by: int) -> tuple[tuple[str, int], ...]:
        return tuple((name, at + by) for name, at in places)

    blocks = []
    for places in sorted(shared):
        if moved(places, -1) in shared:
            continue
        length = 1
        while moved(places, length) in shared:
            length += 1
        blocks.append((window + length - 1, places))
    covered = {(name, at + i) for places in shared for name, at in places for i in range(window)}
    return len(shared), sorted(blocks, key=lambda b: (-b[0], b[1])), covered


def complexity(function: ast.AST) -> int:
    score = 1
    for node in ast.walk(function):
        if isinstance(node, BRANCHES):
            score += 1
        elif isinstance(node, ast.BoolOp):
            score += len(node.values) - 1
        elif isinstance(node, ast.comprehension):
            score += 1 + len(node.ifs)
    return score


def functions(trees: Mapping[str, ast.Module]) -> list[tuple[int, str, int, str, int]]:
    """(score, file, line, name, lines) of every function, highest score first."""
    found = [(complexity(node), name, node.lineno, node.name, node.end_lineno - node.lineno + 1)
             for name, tree in trees.items() for node in ast.walk(tree)
             if isinstance(node, DEFINED)]
    return sorted(found, key=lambda f: (-f[0], f[1], f[2]))


def module_name(path: str) -> str:
    parts = path.removeprefix("src/").removesuffix(".py").split("/")
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def imports(tree: ast.AST, later: bool = False) -> list[tuple[ast.Import | ast.ImportFrom, bool]]:
    """Every import statement, and whether it waits: in a function or under TYPE_CHECKING."""
    if isinstance(tree, (ast.Import, ast.ImportFrom)):
        return [(tree, later)]
    if isinstance(tree, ast.If) and ast.unparse(tree.test).endswith("TYPE_CHECKING"):
        return ([found for node in tree.body for found in imports(node, True)]
                + [found for node in tree.orelse for found in imports(node, later)])
    later = later or isinstance(tree, (*DEFINED, ast.Lambda))
    return [found for node in ast.iter_child_nodes(tree) for found in imports(node, later)]


def import_graphs(trees: Mapping[str, ast.Module]) -> tuple[Graph, Graph]:
    """(edges made on import, all edges) between the measured modules."""
    modules = {module_name(path): path for path in trees}
    stems: dict[str, list[str]] = {}  # scripts, tools and deploy import each other by bare name
    for module, path in modules.items():
        if not path.startswith("src/"):
            stems.setdefault(module.rpartition(".")[2], []).append(module)

    def resolve(name: str, module: str) -> str:
        sibling = f"{module.rpartition('.')[0]}.{name}"
        if not modules[module].startswith("src/") and sibling in modules:
            return sibling
        if name in modules:
            return name
        return stems[name][0] if len(stems.get(name, ())) == 1 else ""

    top: Graph = {module: set() for module in modules}
    every: Graph = {module: set() for module in modules}
    for module, path in modules.items():
        package = module.split(".")
        if not path.endswith("__init__.py"):
            package.pop()
        for node, later in imports(trees[path]):
            if isinstance(node, ast.Import):
                targets = [resolve(alias.name, module) for alias in node.names]
            else:
                base = package[:len(package) - node.level + 1] if node.level else []
                source = ".".join([*base, *filter(None, [node.module])])
                targets = [resolve(f"{source}.{alias.name}", module) or resolve(source, module)
                           for alias in node.names]
            for target in set(targets) - {"", module}:
                every[module].add(target)
                if not later:
                    top[module].add(target)
    return top, every


def cycles(graph: Graph) -> list[list[str]]:
    """The groups of two or more modules that reach each other (Tarjan)."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    found: list[list[str]] = []

    def visit(node: str) -> None:
        index[node] = low[node] = len(index)
        stack.append(node)
        for other in sorted(graph.get(node, ())):
            if other not in index:
                visit(other)
                low[node] = min(low[node], low[other])
            elif other in stack:
                low[node] = min(low[node], index[other])
        if low[node] == index[node]:
            group = stack[stack.index(node):]
            del stack[stack.index(node):]
            if len(group) > 1:
                found.append(sorted(group))

    for node in sorted(graph):
        if node not in index:
            visit(node)
    return sorted(found)


def report(root: Path, names: Sequence[str]) -> str:
    texts = {name: (root / name).read_text(encoding="utf-8") for name in names}
    lines = {name: code_lines(text) for name, text in texts.items()}
    total = sum(map(len, lines.values()))
    out = [f"量測檔案 {len(names)}（tests/ 以外已追蹤 .py），有效行 {total}"]
    for window in WINDOWS:
        count, blocks, covered = duplicates(lines, window)
        out.append(f"跨檔重複（{window} 行）：窗口 {count}，合併區塊 {len(blocks)}，"
                   f"涵蓋 {len(covered)} 行（{len(covered) / (total or 1):.3%}）")
        out += [f"  {length} 行：" + "、".join(
                    f"{name}:{lines[name][at][0]}-{lines[name][at + length - 1][0]}"
                    for name, at in places)
                for length, places in blocks]
    trees = {name: ast.parse(text, name) for name, text in texts.items()}
    found = functions(trees)
    out.append(f"函式 {len(found)}，複雜度 proxy≥{HIGH} 者 {sum(f[0] >= HIGH for f in found)}；"
               f"最高 {SHOWN}：")
    out += [f"  {score} {name}:{line} {function}（{length} 行）"
            for score, name, line, function, length in found[:SHOWN]]
    for label, graph in zip(("匯入時", "含函內與型別匯入"), import_graphs(trees)):
        groups = cycles(graph)
        out.append(f"匯入環（{label}）：邊 {sum(map(len, graph.values()))}，環 {len(groups)}")
        out += [f"  {len(group)} 模組：{'、'.join(group)}" for group in groups]
    return "\n".join(out)


def main(arguments: Sequence[str]) -> int:
    root = Path(arguments[0] if arguments else Path(__file__).parent.parent).resolve()
    print(report(root, python_files(root)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

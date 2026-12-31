"""T-277: import cycles inside lotto_studio.data, imports in functions and under
TYPE_CHECKING included. STATIC (D-089): the sources are parsed, nothing runs."""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "src" / "lotto_studio" / "data"
# daily.py needs due.py, and due.awaiting_dates reads the daily rows when it is called.
KNOWN = {frozenset({"daily", "due"})}


def graph() -> dict[str, set[str]]:
    """module -> the modules of this package it names in any import."""
    names = {path.stem for path in DATA.glob("*.py")} - {"__init__"}
    out = {}
    for name in names:
        found: set[str] = set()
        for node in ast.walk(ast.parse((DATA / f"{name}.py").read_text("utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                found |= {node.module} if node.module else {a.name for a in node.names}
        out[name] = found & names
    return out


def cycles(edges: dict[str, set[str]]) -> set[frozenset[str]]:
    def reached(start: str) -> set[str]:
        seen, todo = set(), [start]
        while todo:
            for name in edges[todo.pop()] - seen:
                seen.add(name)
                todo.append(name)
        return seen

    reach = {name: reached(name) for name in edges}
    return {frozenset(o for o in reach[name] if name in reach[o])
            for name in edges if name in reach[name]}


class DataImportTest(unittest.TestCase):
    def test_no_new_cycle(self) -> None:
        self.assertEqual(cycles(graph()), KNOWN)

    def test_every_import_of_the_package_is_relative(self) -> None:
        """Else the graph above would not see it."""
        for path in DATA.glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text("utf-8"))):
                if isinstance(node, ast.Import):
                    self.assertFalse([a.name for a in node.names
                                      if a.name.startswith("lotto_studio")], path.name)
                if isinstance(node, ast.ImportFrom) and node.level == 0:
                    self.assertFalse(str(node.module).startswith("lotto_studio"), path.name)


if __name__ == "__main__":
    unittest.main()

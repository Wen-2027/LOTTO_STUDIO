"""tools/debt_baseline.py on the real files of this repository and altered copies of them
(D-089). Nothing here pins a debt number: removing debt must not fail a test.
"""
from __future__ import annotations

import ast
import contextlib
import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import debt_baseline  # noqa: E402

GATE, STATUS = "tools/check_repo.py", "tools/status.py"


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


class RealRepositoryTest(unittest.TestCase):
    def test_the_tracked_files_outside_tests_are_measured_the_same_way_twice(self) -> None:
        names = debt_baseline.python_files(ROOT)
        self.assertEqual(names, sorted(set(names)))
        for name in ("streamlit_app.py", "tools/debt_baseline.py", "deploy/nas/install.py"):
            self.assertIn(name, names)
        self.assertFalse([n for n in names if n.startswith("tests/") or not n.endswith(".py")])
        printed = []
        for _ in range(2):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(debt_baseline.main([str(ROOT)]), 0)  # it only reports
            printed.append(output.getvalue())
        self.assertEqual(printed[0], printed[1])

    def test_relative_imports_are_followed(self) -> None:
        trees = {name: ast.parse(read(name)) for name in debt_baseline.python_files(ROOT)}
        top, _ = debt_baseline.import_graphs(trees)
        self.assertIn("lotto_studio.backtest.baseline", top["lotto_studio.backtest"])


class RuleTest(unittest.TestCase):
    def test_only_blank_and_whole_line_comments_are_dropped(self) -> None:
        source = read(GATE).split("\n")
        kept = dict(debt_baseline.code_lines(read(GATE)))
        for number, line in enumerate(source, 1):
            dropped = not line.strip() or line.strip().startswith("#")
            self.assertEqual(kept.get(number), None if dropped else line.strip(), number)

    def test_a_repeat_counts_only_across_files_and_joins_into_one_block(self) -> None:
        part = debt_baseline.code_lines(read(GATE))[:12]
        self.assertEqual(debt_baseline.duplicates({GATE: part}, 8), (0, [], set()))
        self.assertEqual(debt_baseline.duplicates({GATE: part + part}, 8), (0, [], set()))
        count, blocks, covered = debt_baseline.duplicates({GATE: part, STATUS: part}, 8)
        self.assertEqual((count, blocks, len(covered)), (5, [(12, ((GATE, 0), (STATUS, 0)))], 24))

    def test_the_complexity_of_real_functions(self) -> None:
        trees = {GATE: ast.parse(read(GATE))}
        scores = {name: score for score, _, _, name, _ in debt_baseline.functions(trees)}
        self.assertEqual(scores["has_session_reference"], 2)  # one extra boolean operand
        self.assertEqual(scores["tracked_files"], 3)          # a comprehension with a condition
        self.assertEqual(scores["is_allowed"], 5)             # a branch and three operands

    def test_when_an_import_runs_decides_which_graph_has_it(self) -> None:
        line, gate = "\nimport check_repo\n", "tools.check_repo"
        self.assertIn(line, read(STATUS))
        for waits, moved in (
                (False, line),
                (True, "\ndef later() -> None:\n    import check_repo\n"),
                (True, "\nif TYPE_CHECKING:\n    import check_repo\n")):
            with self.subTest(moved=moved):
                top, every = debt_baseline.import_graphs({
                    GATE: ast.parse(read(GATE)),
                    STATUS: ast.parse(read(STATUS).replace(line, moved, 1))})
                self.assertEqual(gate in top["tools.status"], not waits)
                self.assertIn(gate, every["tools.status"])

    def test_an_import_back_closes_a_cycle(self) -> None:
        trees = {GATE: ast.parse(read(GATE)), STATUS: ast.parse(read(STATUS))}
        self.assertEqual(debt_baseline.cycles(debt_baseline.import_graphs(trees)[0]), [])
        back = read(GATE).replace("\nimport ast\n", "\nimport ast\nimport status\n")
        trees[GATE] = ast.parse(back)
        self.assertEqual(debt_baseline.cycles(debt_baseline.import_graphs(trees)[0]),
                         [["tools.check_repo", "tools.status"]])


if __name__ == "__main__":
    unittest.main()

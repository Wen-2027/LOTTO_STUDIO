"""C2 defects F1, F2, F3 and F5 (T-59, D-089). No draw, response or log record is made up.

Only F2 runs: a real due check ended by a real timeout on an empty directory. The rest are
STATIC checks of code structure; they do not show how a refusal, a manual command or a cut
off update behaves at run time, which stays unverified.
"""
from __future__ import annotations

import ast
import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts", "deploy/nas"):
    sys.path.insert(0, str(ROOT / extra))

import nas_run  # noqa: E402


def function(path: str, name: str) -> ast.FunctionDef:
    tree = ast.parse((ROOT / path).read_text("utf-8"))
    return next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)


def calls(tree: ast.AST) -> list[str]:
    return [ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)]


class DueTimeoutTest(unittest.TestCase):
    def test_a_due_check_that_does_not_end_is_a_failed_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {"LOTTO_DATA_DIR": tmp, "LOTTO_RUN_TIMEOUT": "0.001"}
            said = io.StringIO()
            with contextlib.redirect_stderr(said):
                self.assertIsNone(nas_run._due_code(env, ROOT, subprocess.run))
            self.assertIn("due check failed", said.getvalue())

    def test_the_schedule_asks_only_through_the_guarded_check(self) -> None:
        self.assertNotIn("run", calls(function("deploy/nas/nas_run.py", "run_scheduled")))


class StaticTest(unittest.TestCase):
    def test_a_refusal_by_the_agency_is_recorded_whatever_fails_later(self) -> None:
        body = function("src/lotto_studio/data/update.py", "run_update").body
        guard = next(n for n in body if isinstance(n, ast.Try)
                     and "_record_hold" in calls(ast.Module(n.finalbody, [])))
        inside = calls(ast.Module(guard.body, []))
        for name in ("_failed_years", "years_with_gaps", "_unfinished_year", "download_years"):
            self.assertIn(name, inside)
        after_asking = body[body.index(guard) - 1]  # the agency block: nothing in between
        self.assertIn("ask_agency", calls(after_asking))

    def test_manual_commands_ask_only_under_the_hold(self) -> None:
        for name in ("probe", "index", "years"):
            tree = function("scripts/data_cli.py", name)
            held = {id(n) for w in ast.walk(tree) if isinstance(w, ast.With)
                    and ast.unparse(w.items[0].context_expr).startswith("request_hold(")
                    for n in ast.walk(w)}
            asked = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                     and (ast.unparse(n.func) in ("ask", "download_years")
                          or ast.unparse(n.func).endswith("Fetcher().get"))]
            self.assertTrue(asked, name)
            self.assertTrue(all(id(n) in held for n in asked), name)

    def test_the_settings_in_use_are_never_moved_away(self) -> None:
        for node in ast.walk(function("deploy/nas/install.py", "switch")):
            if isinstance(node, ast.Call) and ast.unparse(node.func) == "os.replace":
                self.assertNotEqual(ast.unparse(node.args[0]), "str(self.config)")


if __name__ == "__main__":
    unittest.main()

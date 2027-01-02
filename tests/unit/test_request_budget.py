"""T-254: where `update` asks a lottery source, so that the limits written in
deploy/nas/README.md stay true. STATIC (D-089): the sources are parsed, nothing runs."""
from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOOPS = (ast.For, ast.While, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def function(name: str, function_name: str) -> ast.FunctionDef:
    tree = ast.parse((ROOT / name).read_text("utf-8"))
    return next(n for n in ast.walk(tree)
                if isinstance(n, ast.FunctionDef) and n.name == function_name)


def calls(node: ast.AST, *names: str) -> list[ast.Call]:
    return [n for n in ast.walk(node)
            if isinstance(n, ast.Call) and ast.unparse(n.func) in names]


def repeated(node: ast.AST) -> list[ast.AST]:
    """The loops and comprehensions inside ``node``."""
    return [n for n in ast.walk(node) if isinstance(n, LOOPS)]


ASKING = ("fetcher.get", "robots_rules", "ask_agency", "download_years")


class RequestBudgetTest(unittest.TestCase):
    def test_a_run_asks_each_source_at_these_places_only(self) -> None:
        for name, wanted in (
                ("run_update", ["ask_agency", "download_years", "fetcher.get"]),
                ("ask_agency", ["fetcher.get", "robots_rules"])):
            with self.subTest(name=name):
                body = function("src/lotto_studio/data/update.py", name)
                found = calls(body, *ASKING)
                self.assertEqual(sorted(ast.unparse(n.func) for n in found), wanted)
                for loop in repeated(body):
                    self.assertFalse(calls(loop, *ASKING))

    def test_the_downloads_ask_robots_once_a_host_and_a_file_once(self) -> None:
        body = function("src/lotto_studio/data/download.py", "download_years")
        self.assertEqual(len(calls(body, "robots_rules")), 1)
        self.assertEqual(len(calls(body, "fetcher.get")), 1)
        per_host = next(n for n in ast.walk(body) if isinstance(n, ast.DictComp)
                        and calls(n, "robots_rules"))
        self.assertEqual(ast.unparse(per_host.key), "netloc")
        per_year = [n for n in repeated(body) if calls(n, "fetcher.get")]
        self.assertEqual([ast.unparse(n.iter) for n in per_year], ["links.items()"])

    def test_an_update_tries_each_address_once(self) -> None:
        for name, fetchers in (("update", 1), ("_update_yearly", 1), ("probe", 1)):
            with self.subTest(name=name):
                made = calls(function("scripts/data_cli.py", name), "Fetcher")
                self.assertEqual(len(made), fetchers)
                for call in made:
                    self.assertIn("attempts=1", [ast.unparse(k) for k in call.keywords])

    def test_no_repeat_is_offered_while_the_daily_page_is_in_use(self) -> None:
        body = function("scripts/data_cli.py", "due_cmd").body
        branch = next(n for n in body if isinstance(n, ast.If)
                      and ast.unparse(n.test) == "daily.enabled()")

        def answers(nodes: list[ast.stmt]) -> list[str]:
            return [ast.unparse(r.value) for n in nodes for r in ast.walk(n)
                    if isinstance(r, ast.Return)]

        self.assertEqual(answers(branch.body), ["6"])
        self.assertEqual(answers(branch.orelse), ["3"])
        self.assertNotIn("3", answers([n for n in body if n is not branch]))


class EvidenceBlockTest(unittest.TestCase):
    def test_it_prints_the_logs_the_code_writes_and_only_reads(self) -> None:
        """T-286. Static: the NAS was not asked."""
        readme = (ROOT / "deploy/nas/README.md").read_text("utf-8")
        block = re.search(r"### 一次收集定時執行的證據\n.*?```powershell\n(.*?)```", readme, re.S)[1]
        tree = ast.parse((ROOT / "src/lotto_studio/data/daily.py").read_text("utf-8"))
        daily_log = next(n.value.value for n in tree.body if isinstance(n, ast.Assign)
                         and ast.unparse(n.targets[0]) == "LOG_FILE")
        self.assertIn('"update_log.jsonl"',
                      (ROOT / "src/lotto_studio/data/update.py").read_text("utf-8"))
        # one read of each log, filtered there: no line of them is printed as it is
        self.assertIn("$exec cat /data/`$1.jsonl 2>/dev/null)", block)
        self.assertEqual(re.findall(r"pick (\w+)[^;(]*;", block),
                         [Path(name).stem for name in ("update_log.jsonl", daily_log)])
        self.assertEqual(sorted(set(re.findall(r"\$(?:exec|cli) ([\w-]+)", block))),
                         ["cat", "date", "printenv", "status", "true"])
        # the fields the filter takes are the ones the two writers give, in that order
        for name, function_name in (("daily.py", "log"), ("update.py", "log_run")):
            made = next(n for n in ast.walk(function(f"src/lotto_studio/data/{name}",
                                                     function_name)) if isinstance(n, ast.Dict))
            self.assertEqual([key.value for key in made.keys[:2]], ["at", "status"])
        written = calls(function("src/lotto_studio/data/daily.py", "run"), "log")
        extra = {k.arg for call in written for k in call.keywords if k.arg}
        extra |= {key.value for call in written for k in call.keywords
                  if k.arg is None and isinstance(k.value, ast.Dict) for key in k.value.keys}
        self.assertLessEqual({"for", "stored"}, extra)
        for field in ("for", "stored"):
            self.assertIn(f"s/|.*.{field}.:.*/ {field}=?/", block)  # not known is not absent
        for command, allowed in (  # both only read; neither prints a setting or a secret
                ("date", r"-u -r /data/publish_state\.json\)"),
                ("printenv", r"LOTTO_STUDIO_BUNDLE_REPO\)")):
            self.assertEqual(len(re.findall(rf"\$exec {command} ", block)),
                             len(re.findall(rf"\$exec {command} {allowed}", block)))
        self.assertNotRegex(block, r"[\w$] > ")  # nothing is written on the NAS


if __name__ == "__main__":
    unittest.main()

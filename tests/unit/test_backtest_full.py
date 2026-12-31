"""全歷史回測工具（T-102）的進度檔、接續與拒絕：不含任何開獎資料（D-089、D-090）。

這裡「判定一期」只把沒有號碼的期數加一，只看記帳；資料目錄是空的，歷史是空段。走步、
彙總真實結果、引擎與檢定輸出只能在擁有者電腦上以真實資料執行，這裡都沒有執行。

T-237 另以靜態核證守住：引擎條件即「策略回測」頁的預設、預設種子 1 與暖身 0、每個區段
分開走步且第 t 期只交給 walk_forward 該區段與 t。
"""
from __future__ import annotations

import ast
import contextlib
import io
import json
import secrets
import signal
import sys
import tempfile
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))

import backtest_full as tool  # noqa: E402
import numpy as np  # noqa: E402

from lotto_studio.backtest import baseline  # noqa: E402
from lotto_studio.domain.conditions import DEFAULT_RELAX_ORDER, default_conditions  # noqa: E402
from lotto_studio.domain.games import GAMES  # noqa: E402
from lotto_studio.domain.models import (DEFAULT_NODE_LIMIT,  # noqa: E402
                                        DEFAULT_TIME_LIMIT_MS, parse_request)
from lotto_studio.domain.prizes import TABLES  # noqa: E402
from lotto_studio.ui.limits import DEFAULT_TICKETS  # noqa: E402
from lotto_studio.ui.texts import corroborated_notice  # noqa: E402

TOTAL = 7
TOTALS = {"L": TOTAL}


def ident(**changed) -> dict:
    return {**tool.identity("random", 1, 1, 0, {"L": [[]]}), **changed}


def count_only(game: str, i: int, t: int, tally: tool.Tally) -> tool.Tally:
    return replace(tally, groups={(0, None, False): tally.done + 1})


def advance(path: Path, judge=count_only, batch: int = 3, minutes=None) -> int:
    tallies = tool.load_state(path, ident(), TOTALS)
    with contextlib.redirect_stderr(io.StringIO()):
        tool.advance(path, ident(), tallies, {"L": [(0, t) for t in range(TOTAL)]}, judge,
                     batch, minutes)
    return tallies["L"].done


def main(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = tool.main(list(argv))
    return code, out.getvalue()


class FolderTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "state.json"


class AdvanceTest(FolderTest):
    def test_batches_are_saved_and_a_real_interrupt_keeps_finished_periods(self) -> None:
        asked, on_disk = [], []

        def judge(game, i, t, tally):
            asked.append(t)
            on_disk.append(tool.load_state(self.path, ident(), TOTALS)["L"].done)
            if t == 5 and asked.count(5) == 1:
                signal.raise_signal(signal.SIGINT)
            return count_only(game, i, t, tally)

        self.assertEqual(advance(self.path, judge), 5)
        self.assertEqual(on_disk, [0, 0, 0, 3, 3, 3])  # one write per 3 periods
        self.assertEqual(tool.load_state(self.path, ident(), TOTALS)["L"].done, 5)
        self.assertEqual(advance(self.path, judge), TOTAL)
        self.assertEqual(asked, [0, 1, 2, 3, 4, 5, 5, 6])  # only the unfinished one again
        self.assertEqual(tool.load_state(self.path, ident(), TOTALS)["L"].done, TOTAL)

    def test_no_time_left_judges_and_writes_nothing(self) -> None:
        self.assertEqual(advance(self.path, self.fail, minutes=0), 0)
        self.assertEqual(list(self.folder.iterdir()), [])


class RefusalTest(FolderTest):
    def refused(self, content: bytes, expect: dict | None = None, totals=None) -> str:
        self.path.write_bytes(content)
        with self.assertRaises(tool.Refused) as caught:
            tool.load_state(self.path, expect or ident(), totals or TOTALS)
        self.assertEqual(self.path.read_bytes(), content)  # never rewritten
        return str(caught.exception)

    def test_damaged_or_foreign_files_are_refused(self) -> None:
        advance(self.path)
        good = self.path.read_bytes()
        stored = json.loads(good)
        stored["games"]["L"]["time_limited"] = 1
        for content in (b"", good[:-20], secrets.token_bytes(64), b"[1]", b"{}",
                        b"[" * 100_000, json.dumps(stored).encode(),
                        good + b" " * tool.MAX_BYTES):
            with self.subTest(size=len(content)):
                self.refused(content)

    def test_other_settings_data_or_code_are_refused_by_name(self) -> None:
        advance(self.path)
        good = self.path.read_bytes()
        for key, value, name in (("seed", 2, "種子"), ("m", 2, "注數"), ("warmup", 1, "暖身"),
                                 ("strategy", "engine", "策略"), ("code", "0", "程式"),
                                 ("history", {"L": [], "P": []}, "歷史資料")):
            with self.subTest(key=key):
                self.assertIn(name, self.refused(good, ident(**{key: value})))

    def test_counts_that_do_not_fit_are_refused_even_with_a_right_checksum(self) -> None:
        advance(self.path)
        self.refused(self.path.read_bytes(), totals={"L": TOTAL - 1})
        self.refused(self.path.read_bytes(), totals={"L": TOTAL, "P": TOTAL})
        tool.save_state(self.path, ident(), {"L": tool.Tally(extra_hits=1)})
        self.refused(self.path.read_bytes())

    def test_the_file_holds_counts_and_hashes_only(self) -> None:
        advance(self.path)
        stored = json.loads(self.path.read_bytes())
        self.assertEqual(set(stored), {"format", "identity", "games", "checksum"})
        self.assertEqual(set(stored["games"]["L"]), tool.TALLY_FIELDS)


class CommandTest(FolderTest):
    def test_an_empty_data_directory_is_no_data_and_writes_nothing(self) -> None:
        data = self.folder / "data"
        data.mkdir()
        code, said = main("--data-dir", str(data), "--state", str(self.path))
        self.assertEqual(code, 3, said)
        self.assertEqual(list(self.folder.rglob("*")), [data])

    def test_the_state_file_stays_outside_the_data_and_the_program(self) -> None:
        for state in (self.folder / "s.json", ROOT / "s.json"):
            with self.subTest(state=state):
                code, said = main("--data-dir", str(self.folder), "--state", str(state))
                self.assertEqual(code, 2, said)
                self.assertFalse(state.exists())

    def test_bad_arguments(self) -> None:
        base = ["--data-dir", str(self.folder), "--state", str(self.path)]
        for extra in (["--m", "0"], ["--m", "7"], ["--seed", "-1"], ["--batch", "0"],
                      ["--warmup", "-1"], ["--minutes", "nan"], ["--compared", "0"],
                      ["--self-check", "0"]):
            with self.subTest(extra=extra), self.assertRaises(SystemExit):
                main(*base, *extra)
        with self.assertRaises(SystemExit):
            main("--data-dir", str(self.folder))


def written(path: Path, *names: str) -> str:
    """The function reached through `names` (nested), as ast writes it."""
    node: ast.AST = ast.parse(path.read_text("utf-8"))
    for name in names:
        node = next(n for n in ast.walk(node)
                    if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.unparse(node)


class SettingsGuardTest(unittest.TestCase):
    """T-237：只用正式程式的合法參數與原始碼；不走步、不建任何開獎紀錄。"""

    def test_the_engine_gets_the_page_defaults(self) -> None:
        for game, spec in GAMES.items():
            request = parse_request(tool.settings(game, DEFAULT_TICKETS, 1))
            self.assertEqual(
                (request.m, request.mode, request.h4_disjoint, request.h6_second_disjoint,
                 request.conditions, request.relax_order, request.node_limit,
                 request.time_limit_ms),
                (DEFAULT_TICKETS, "auto_relax", True, True, default_conditions(spec),
                 DEFAULT_RELAX_ORDER, DEFAULT_NODE_LIMIT, DEFAULT_TIME_LIMIT_MS))
        page = written(ROOT / "src/lotto_studio/ui/backtest_view.py", "_settings")
        for part in ("{'game': game, 'm': m, 'mode': 'auto_relax', 'h4_disjoint': True}",
                     "settings['h6_second_disjoint'] = True", "DEFAULT_TICKETS",
                     "init('w_bt_seed', 1)"):
            self.assertIn(part, page)
        args = tool.parse(["--data-dir", "d", "--state", "s"])
        self.assertEqual((args.strategy, args.m, args.seed, args.warmup, args.compared),
                         ("engine", DEFAULT_TICKETS, 1, 0, None))

    def test_each_segment_is_walked_alone_and_period_t_gets_only_it(self) -> None:
        source = ROOT / "scripts/backtest_full.py"
        for names, part in (
                (("places",), "return [(i, t) for i, part in enumerate(parts) "
                              "for t in range(warmup, len(part))]"),
                (("judge_one",), "walk_forward(game, part, strategy, warmup=t, stop=t + 1)"),
                (("run", "judge"), "judge_one(game, parts[game][i], t, made[game], tally)"),
                (("run",), "found, years = game_data(args.data_dir, game)"),
                (("run",), "parts[game], joined[game] = (found, years)"),
                (("run",), "report(game, tally, ident['history'][game], joined[game], "),
                (("run",), "todo = {game: places(found, args.warmup) "
                           "for game, found in parts.items()}"),
                (("make_strategy",), "EngineStrategy(settings(game, m, seed))")):
            with self.subTest(part=part):
                self.assertIn(part, written(source, *names))


class SingleReadTest(unittest.TestCase):
    """T-269：區段與佐證接合年度出自同一份快照的同一次解析。只看原始碼（沒有開獎資料）。"""

    def test_each_game_is_read_and_parsed_once(self) -> None:
        shared = ROOT / "scripts/research_check.py"
        reader, parser = written(shared, "game_data"), written(shared, "verified")
        self.assertEqual(reader.count("read_bytes("), 1)
        self.assertEqual(reader.count("verified(content)"), 1)
        for once in ("draws.load_canonical(content)", "quality.assess("):
            self.assertEqual(parser.count(once), 1, once)
        self.assertNotIn("read_bytes(", parser)
        run = written(ROOT / "scripts/backtest_full.py", "run")
        self.assertEqual(run.count("game_data("), 1)
        for again in ("read_bytes(", "segments(", "assess(draws", "load_canonical("):
            self.assertNotIn(again, run)


class JoinedMarkerTest(unittest.TestCase):
    """T-249：空的彙總只印表頭。雜湊欄是佔位字、年度是直接傳入的參數，不含任何開獎資料。"""

    def test_each_joined_segment_prints_its_marker_under_its_own_hash(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            tool.report("L", tool.Tally(), ["甲", "乙", "丙"], [[101], [], [103, 104]],
                        "random", 1)
        first = corroborated_notice("[L] 區段 1 ", [101])
        third = corroborated_notice("[L] 區段 3 ", [103, 104])
        self.assertEqual(out.getvalue().splitlines()[2:], [
            "[L] 區段 1 history_hash 甲", first,
            "[L] 區段 2 history_hash 乙",
            "[L] 區段 3 history_hash 丙", third,
            "[L] 沒有任何號碼，無法比較。"])
        self.assertIn("民國 103 年底與次年之間、民國 104 年底與次年之間", third)


class GroupedBaselineTest(unittest.TestCase):
    def test_counts_alone_give_the_closed_form_mean(self) -> None:
        """只給期數與每期注數（規則與參數，沒有任何開獎或實際命中）。"""
        for game, n in (("L", 49), ("P", 38)):
            table = [t for t in TABLES if t.game == game][-1]
            keys = [(table.first_period, t.name) for t in table.tiers]
            found = baseline.grouped_baseline(
                game, Counter({(5, table, True): 10, (0, None, False): 3}), keys)
            self.assertAlmostEqual(found.total_hits.expected, 50 * 36 / n)
            self.assertEqual(list(found.tiers), keys)
            law = found.total_hits
            self.assertAlmostEqual(float((law.offset + np.arange(law.pmf.size)) @ law.pmf),
                                   50 * 36 / n)


if __name__ == "__main__":
    unittest.main()

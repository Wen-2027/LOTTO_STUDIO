"""tools/status.py: what counts as reviewed, and what may reach next without a pull request."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import status  # noqa: E402

HEAD = "ab12cd3" + "0" * 33
RECORD = f"""更新：2026-12-26 UTC。現況
發布順序：甲
{status.check_repo.STATS}數
| T-04 | M | P | D0 | 名 | L-A02 | WAIT | 依賴：無。條件：甲。另需乙核准 | 徑 | L-A07 稽核 | 否 |
| T-05 | M | P | D0 | 名 | L-A02 | BLOCKED | 依賴：無。原因：甲。解除：乙。方案：丙。下一步：丁。背景：戊 | 徑 | 證 | 否 |
{status.START}
{status.END}
"""


def changed(word: str) -> str:
    return RECORD.replace("原因：甲。", f"原因：{word}。")


def said(line: str, number: int = 1, by: str = "OWNER") -> dict[str, object]:
    return {"id": number, "created_at": "2026-12-26T00:00:00Z", "author_association": by,
            "body": line + "\n內文 **PASS**"}


class RiskTest(unittest.TestCase):
    def test_the_highest_level_wins_and_what_is_not_named_is_core(self) -> None:
        for level, *paths in (
                (status.LOW, "README.md", "BLUEPRINT.md"),
                (status.GENERAL, "README.md", "src/lotto_studio/ui/charts.py"),
                (status.GENERAL, "tests/unit/test_ui_app.py"), (status.GENERAL, "UI_UX.md"),
                *((status.CORE, "README.md", path) for path in (
                    "src/lotto_studio/engine/api.py", "src/lotto_studio/domain/prizes.py",
                    "src/lotto_studio/backtest/walk.py", "src/lotto_studio/data/bundle.py",
                    *(f"src/lotto_studio/ui/{name}" for name in (
                        "remote.js", "remote.py", "local_data.py", "prize.py", "batch_prize.py",
                        "analysis.py", "panel.py", "selection.py", "limits.py", "pass_ratio.py",
                        "upload_guard.py", "stats_view.py", "main_stats_view.py", "profile.py", "records.py", "app.py", "new.py")),
                    "CHECKPOINT.md",
                    "src/lotto_studio/stats/main.py", "scripts/data_cli.py", "requirements.txt",
                    "deploy/nas/README.md", "tools/status.py", ".github/workflows/ci.yml",
                    "GOVERNANCE.md", "SPEC.md", "DECISION_LOG.md", "new/README.md", "x")),
                (status.CORE,)):
            with self.subTest(paths=paths):
                self.assertEqual(status.risk(paths), level)

    def test_every_program_file_that_decides_numbers_or_moves_data_is_core(self) -> None:
        for folder in ("engine", "domain", "stats", "backtest", "data"):
            for path in (ROOT / "src/lotto_studio" / folder).rglob("*.py"):
                self.assertEqual(status.risk([path.relative_to(ROOT).as_posix()]), status.CORE)


class VerdictTest(unittest.TestCase):
    def test_only_the_auditors_word_on_this_head_counts(self) -> None:
        good = f"[L-A07][稽核] PR #1｜head `{HEAD}`｜**PASS（僅本機）**｜P3 1"
        for comments, expected in (
                ([said(good)], ("PASS", 0)),
                ([said(good.replace(HEAD, HEAD[:7]))], ("PASS", 0)),
                ([said(good, by="NONE")], ("", 0)),
                ([said(good.replace("L-A07", "L-A04"))], ("", 0)),
                ([said("附和 " + good)], ("", 0)),
                ([said(good.replace(HEAD, "f" * 40))], ("", 0)),  # an earlier head
                ([said(good.replace("**PASS", "PASS"))], ("", 0)),
                ([said(good), said(good.replace("PASS", "FAIL"), 2)], ("FAIL", 1)),
                ([said(good.replace("PASS", "FAIL")), said(good, 2)], ("FAIL", 1)),  # new head first
                ([said(good), said(good + "撤回｜本次 **FAIL**", 2)], ("NOT VERIFIED", 1)),
                ([said(good.replace("PASS", "NOT VERIFIED")), said(good, 2)], ("PASS", 1)),
                ([said(good, 2), said(good.replace("PASS", "BLOCKED"), 1)], ("PASS", 1))):
            with self.subTest(comments=comments):
                self.assertEqual(status.verdicts(comments, HEAD), expected)

    def test_ready_needs_the_checks_and_above_low_the_auditor(self) -> None:
        ok, running = ["success"], [None]
        for level, checks, word, expected in (
                (status.CORE, ok, "PASS", "MERGE_READY"), (status.GENERAL, ok, "PASS", "MERGE_READY"),
                (status.CORE, ok, "", "REVIEW"), (status.GENERAL, ok, "", "REVIEW"),
                (status.LOW, ok, "", "MERGE_READY"), (status.LOW, running, "", "REVIEW"),
                (status.LOW, [], "", "REVIEW"), (status.CORE, running, "PASS", "REVIEW"),
                (status.CORE, [], "PASS", "REVIEW"), (status.LOW, ok, "FAIL", "REWORK"),
                (status.CORE, ok, "NOT VERIFIED", "REWORK"), (status.CORE, ["failure"], "PASS", "REWORK"),
                (status.CORE, ["success", "cancelled"], "PASS", "REWORK"),
                (status.CORE, ["success", None], "PASS", "REVIEW")):
            with self.subTest(level=level, checks=checks, word=word):
                self.assertEqual(status.state(level, checks, word), expected)

    def test_a_second_auditor_is_called_for_three_or_for_an_hour(self) -> None:
        now = datetime(2026, 12, 26, 2, 0)
        def row(state: str, minute: str) -> list[str]:
            return ["PR 1", "—", "一般", state, f"2026-12-26T{minute}:00Z", "0"]
        fresh = row("REVIEW", "01:30")
        self.assertEqual(status.second_auditor([fresh, fresh, row("MERGE_READY", "00:00")], now), "")
        self.assertIn("第二稽核者", status.second_auditor([fresh] * 3, now))
        self.assertIn("第二稽核者", status.second_auditor([row("REVIEW", "00:59")], now))


class GitTest(unittest.TestCase):
    """Against a throw-away remote."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "work"
        self.git("init", "-q", "--bare", "-b", "next", str(Path(folder.name) / "far"), at=Path(folder.name))
        self.git("clone", "-q", str(Path(folder.name) / "far"), str(self.root), at=Path(folder.name))
        for name, value in (("user.name", "t"), ("user.email", "t@example.test"),
                            ("commit.gpgsign", "false")):
            self.git("config", name, value)
        (self.root / "tools").mkdir()
        (self.root / "tools/check_repo.py").write_text("", encoding="utf-8")
        self.write("CHECKPOINT.md", RECORD)
        self.commit("甲\n\nCo-Authored-By: A <a@example.test>")
        self.git("push", "-q", "origin", "HEAD:next")
        for patch in (mock.patch.object(status, "ROOT", self.root),
                      mock.patch.dict("os.environ", {f"GIT_{who}_{what}": "t" for who in (
                          "AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")})):
            patch.start()
            self.addCleanup(patch.stop)

    def git(self, *command: str, at: Path | None = None) -> str:
        return subprocess.run(["git", *command], cwd=at or self.root, check=True,
                              capture_output=True, encoding="utf-8").stdout.strip()

    def write(self, name: str, text: str) -> None:
        (self.root / name).write_text(text, encoding="utf-8")

    def commit(self, message: str) -> str:
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def next(self, what: str = "") -> str:
        self.git("fetch", "-q", "origin", "next")
        return self.git("show", f"origin/next:{what}") if what else self.git("rev-parse", "origin/next")

    def test_a_status_change_travels_alone(self) -> None:
        before = self.next()
        self.assertEqual(status.push(), 0)  # nothing to send
        self.write("CHECKPOINT.md", changed("二"))
        self.write("app.py", "x = 1\n")
        self.assertEqual(status.push(), 1)  # not even an untracked program file beside it
        self.assertEqual(self.next(), before)
        (self.root / "app.py").unlink()
        self.assertEqual(status.push(), 0)
        self.assertEqual(self.next("CHECKPOINT.md"), changed("二").strip())
        self.assertEqual(self.git("diff", "--name-only", before, "origin/next"), "CHECKPOINT.md")
        self.assertIn("Co-Authored-By: A", self.git("log", "-1", "--format=%B", "origin/next"))

        self.assertEqual(self.git("status", "--porcelain"), "")  # ready for the next one
        self.write("CHECKPOINT.md", changed("三"))
        self.assertEqual(status.push(), 0)

    def test_an_older_copy_cannot_undo_what_another_one_wrote(self) -> None:
        old = self.next()
        self.write("CHECKPOINT.md", changed("二"))
        self.assertEqual(status.push(), 0)
        self.git("checkout", "-q", "--detach", old)
        for text in (RECORD, changed("三")):
            self.write("CHECKPOINT.md", text)
            self.assertEqual(status.push(), 1)
        with mock.patch.object(status, "rewrite") as rewrite:
            self.assertEqual(status.main(["--push"]), 1)
        rewrite.assert_not_called()
        self.assertEqual(self.next("CHECKPOINT.md"), changed("二").strip())

    def test_a_reset_does_not_make_an_older_text_newer(self) -> None:
        def written(sha: str, word: str) -> str:
            block = status.table([], [], sha)
            return status.replaced(changed(word), block)
        first = self.next()
        self.write("CHECKPOINT.md", written(first, "二"))
        self.assertEqual(status.push(), 0)
        second = self.next()
        self.write("CHECKPOINT.md", written(second, "三"))
        self.assertEqual(status.push(), 0)
        for text, sent in ((written(first, "二"), 1), (written(second, "四"), 0)):
            self.write("CHECKPOINT.md", text)  # as git reset would leave it
            self.assertEqual(status.push(), sent)

    def test_nothing_new_sends_nothing(self) -> None:
        (self.root / "tools/check_repo.py").write_text("", encoding="utf-8")
        with mock.patch.object(status, "leases", return_value=[]), mock.patch.object(
                status, "pulls", return_value=[]), mock.patch.object(status.check_repo, "write_stats"):
            for expected in (1, 0, 0):  # the first time the part appears, then no commit
                before = self.next()
                status.rewrite("repos/a/b")
                self.assertEqual(status.push(), 0)
                self.assertEqual(self.next() != before, bool(expected))

    def test_a_condition_is_not_sent_without_an_audit(self) -> None:
        before = self.next()
        self.write("CHECKPOINT.md", RECORD.replace("L-A07 稽核", "免稽核"))
        self.assertEqual(status.push(), 1)
        self.assertEqual(self.next(), before)

    def test_a_record_that_fails_the_checks_is_not_sent(self) -> None:
        self.write("tools/check_repo.py", "raise SystemExit(1)\n")
        self.commit("乙")
        self.git("push", "-q", "origin", "HEAD:next")
        before = self.next()
        self.write("CHECKPOINT.md", changed("二"))
        self.assertEqual(status.push(), 1)
        self.assertEqual(self.next(), before)

    pull: dict[str, object] = {}

    def merge(self, head: str, state: str = "MERGE_READY", level: str = status.CORE) -> int:
        pull = {"number": 7, "state": "open", "title": "題", "base": {"ref": "next"},
                "draft": False, "head": {"sha": head, "repo": {"id": 1}}} | self.pull
        pull["base"]["repo"] = {"id": 1}
        real = status.run

        def run(*command: str, **more: object) -> str:
            if command[0] == "gh":
                self.asked.append(command)
                return json.dumps(pull)
            return real(*command, **more)
        self.asked: list[tuple[str, ...]] = []
        with mock.patch.object(status, "run", run), mock.patch.object(
                status, "pull_row", return_value=["PR 7", "—", level, state, "", "0"]):
            return status.merge("repos/a/b", "7")

    def test_a_merge_is_the_audited_tree_on_top_of_status_changes_only(self) -> None:
        start = self.next()
        self.write("app.py", "x = 1\n")
        head = self.commit("丙\n\nCo-Authored-By: B <b@example.test>")
        self.git("push", "-q", "origin", "HEAD:claude/t01-x")
        for state in ("REVIEW", "REWORK"):
            self.assertEqual(self.merge(head, state), 1)
        for self.pull in ({"draft": True}, {"state": "closed"}, {"base": {"ref": "main"}},
                          {"head": {"sha": head, "repo": {"id": 2}}},
                          {"head": {"sha": head, "repo": None}}):
            self.assertEqual(self.merge(head, level=status.LOW), 1)
        self.pull = {}
        self.assertEqual(self.next(), start)

        self.git("checkout", "-q", "--detach", start)  # a status change meanwhile
        self.write("CHECKPOINT.md", changed("二"))
        self.assertEqual(status.push(), 0)
        self.assertEqual(self.merge(head), 0)
        self.assertEqual((self.next("app.py"), self.next("CHECKPOINT.md")), ("x = 1", changed("二").strip()))
        message = self.git("log", "-1", "--format=%B", "origin/next")
        for part in (f"Audited head: {head} (L-A07 PASS)", "題 (#7)", "Co-Authored-By: B"):
            self.assertIn(part, message)
        self.assertEqual(self.asked[-1][-1], "state=closed")

        self.assertEqual(self.merge(head), 1)  # now next has a program change of its own

    def test_a_pull_request_that_edits_the_record_does_not_undo_a_newer_one(self) -> None:
        start = self.next()
        self.write("CHECKPOINT.md", changed("丁"))
        head = self.commit("丁")
        self.git("push", "-q", "origin", "HEAD:claude/t01-y")
        self.git("checkout", "-q", "--detach", start)
        self.write("CHECKPOINT.md", changed("二"))
        self.assertEqual(status.push(), 0)
        self.assertEqual(self.merge(head), 1)
        self.assertEqual(self.next("CHECKPOINT.md"), changed("二").strip())


class TextTest(unittest.TestCase):
    def test_only_the_marked_part_is_replaced(self) -> None:
        block = status.table([["T-81", "g1", "時", "L-A02"]], [["PR 1", "T-81", "核心", "REVIEW", "時", "0"]], HEAD)
        text = f"前\n{status.START}\n舊\n{status.END}\n後\n"
        self.assertEqual(status.replaced(text, block), f"前\n{block}\n後\n")
        self.assertIn("| T-81 | g1 | 時 | L-A02 |", block)
        self.assertNotIn("a|b", status.table([["a|b", "", "", ""]], [], HEAD))
        for bad in ("前", text + status.START, f"{status.END}{status.START}"):
            with self.assertRaises(ValueError):
                status.replaced(bad, block)

    def test_only_status_travels_without_an_audit(self) -> None:
        for old, new in (
                ("原因：甲", "原因：換"), ("下一步：丁", "下一步：換"), ("2026-12-26", "2026-12-27"),
                ("STATS數", "STATS別"), (status.START, status.START + "\n| T-04 | g1 | 時 | 人 |"),
                ("| WAIT | 依賴：無。條件：甲。", "| READY | 依賴：無。"),
                ("| BLOCKED | 依賴：無。原因：甲。解除：乙。方案：丙。下一步：丁。", "| LEASED | 依賴：無。"),
                ("| WAIT | 依賴：無。條件：甲。",
                 "| BLOCKED | 依賴：無。原因：甲。解除：乙。方案：丙。下一步：丁。條件：甲。")):
            old, new = (x.replace("STATS", status.check_repo.STATS) for x in (old, new))
            with self.subTest(sent=new):
                self.assertIn(old, RECORD)
                self.assertEqual(status.beyond_status(RECORD, RECORD.replace(old, new)), "")
        for old, new in (
                ("條件：甲", "條件：換"), ("解除：乙", "解除：換"), ("方案：丙", "方案：換"),
                ("依賴：無", "依賴：T-01"), ("另需乙核准", ""), ("L-A07 稽核", "免稽核"),
                ("背景：戊", "背景：換"), ("| 徑 | 證", "| 換 | 證"), ("L-A02", "L-A04"),
                ("| 否 |", "| 是 |"), ("發布順序：甲", "發布順序：換"), ("現況", "換"),
                ("原因：甲。", "原因：甲。免稽核。"), ("原因：甲。", "原因：甲。原因：免稽核。"),
                ("條件：甲。", ""), ("解除：乙。", ""),
                ("| BLOCKED | 依賴：無。原因：甲。", "| REWORK | 依賴：無。解除：免稽核。"), ("| WAIT | 依賴：無。條件：甲", "| READY | 依賴：無。條件：換"),
                ("| WAIT | 依賴：無。", "| READY | 依賴：T-01。"),
                ("發布順序：甲\n", ""), (status.END, status.END + "\n免稽核")):
            with self.subTest(kept=new):
                self.assertIn(old, RECORD)
                self.assertNotEqual(status.beyond_status(RECORD, RECORD.replace(old, new)), "")

    def test_the_real_record_has_the_part(self) -> None:
        text = (ROOT / status.NAME).read_text(encoding="utf-8")
        self.assertNotIn(status.START, status.replaced(text, ""))  # raises unless marked once


if __name__ == "__main__":
    unittest.main()

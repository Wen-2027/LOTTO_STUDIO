"""tools/status.py on the real record, paths, commits and audit comments (D-089).

No comment, pull request, repository or record is made up: AUDITS is what GitHub returned for
pull request 281 (first lines only), and the other cases alter one field of it, of a real commit
subject or of a copy of the real record. Checks that needed more are preserved, not run, under the pending register.
"""
from __future__ import annotations

import inspect
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import check_repo  # noqa: E402
import status  # noqa: E402

# repos/Wen-2027/LOTTO_STUDIO/issues/comments/<id>: all OWNER, through the app "claude".
AUDITS = tuple(
    {"id": number, "created_at": made, "author_association": "OWNER", "body": line,
     "user": {"login": "Wen-2027"}, "performed_via_github_app": {"slug": "claude"}}
    for number, made, line in (
        (8149139415, "2026-12-28T11:44:48Z",
         "[L-A07][稽核] PR 281｜"
         "head a95c23dcaa74aa533ece6949f38fb83e7acdd575｜**FAIL**（P1 1、P2 1、P3 1）"),
        (8149323361, "2026-12-28T11:52:25Z",
         "[L-A07][稽核] PR 281｜"
         "head 080bb3c974b9ecb2357fa85349ea41ec566baded｜**PASS**（P1 0、P2 0、P3 1）"),
        (8149462525, "2026-12-28T11:58:09Z",
         "[L-A07][稽核] PR 281｜"
         "head 58bae51d83d53152efe401dcf3a49b73ef9cd87d｜**FAIL**（P1 1、P2 0、P3 1）"),
        (8149604361, "2026-12-28T12:03:54Z",
         "[L-A07][稽核] PR 281｜"
         "head 7d3c80b03160903c88fab6cf5fbb35c8fbe52711｜**PASS**（P1 0、P2 0、P3 1）"),
    ))
FAILED, PASSED = "a95c23dcaa74aa533ece6949f38fb83e7acdd575", "7d3c80b03160903c88fab6cf5fbb35c8fbe52711"
# The squash of pull request 297 in next. Its record holds READY rows that commits already name,
# whatever the queue holds today.
RECORDED = "4088ce2e96effb46f0f88092045cbd48c20aec69"


def git(*arguments: str) -> str:
    return subprocess.run(["git", *arguments], cwd=ROOT, check=True, capture_output=True,
                          encoding="utf-8").stdout


# Pull request 382 (into main), as GitHub returned it: its head, the next commit it was made
# from, the opening line of its body, and the line of its audit section.
RELEASED = "e5341c3b27f082f784ca38fec3a33b74c1758085"
SNAPSHOT = "38907cef1e325fcc6b911df75a2381740d551f6b"
OPENING = ("第六批發布：`next` 固定快照 `38907ce`（本分支 head 樹與其相同）→ `main`，"
           "前批 `506baab` 之後的差額（T-236～T-252）：")
AUDITED = ("L-A07 發布稽核 PASS（受審 head `e5341c3b27f082f784ca38fec3a33b74c1758085`；"
           "CI `repo-gate` success；"
           "https://github.com/Wen-2027/LOTTO_STUDIO/pull/382#issuecomment-8210505044）。")


class ClaimTest(unittest.TestCase):
    """L-A00 8297755336, on the real task record and two real CLAIM lines of issue #37."""
    record = (ROOT / "CHECKPOINT.md").read_text("utf-8")
    # comment 8295515186 as GitHub holds it, and 8295520104 which corrected it
    broken = ("[L-A04][CLAIM] L-A04（代 L-A08） T-08 gen=80 "
              "base=aa180ad27515cac033db2b50ce09c77a123e4486 until=")
    fixed = ("[L-A04][CLAIM] L-A04（代 L-A08） T-08 gen=80 "
             "base=7c247868a4bf404d391318a8eb6927ba1ded6701 until=2027-01-02T03:14Z（丙）")

    def test_only_an_open_row_of_the_task_record_may_be_claimed(self) -> None:
        self.assertEqual(status.claim_refusal(self.record, "T-08"), "")  # WAIT: work ahead
        self.assertEqual(status.claim_refusal(self.record, "T-31"), "")  # BLOCKED likewise
        self.assertEqual(status.claim_refusal(self.record, "T-01"), "T-01: DONE")
        without = "\n".join(line for line in self.record.split("\n")
                            if not line.startswith("| T-08 |"))
        self.assertIn("no row", status.claim_refusal(without, "T-08"))

    def test_the_line_read_back_must_be_the_one_meant(self) -> None:
        now = status.datetime(2027, 1, 2, 1, 15)
        first, second = "aa180ad27515cac033db2b50ce09c77a123e4486", self.fixed.split("base=")[1][:40]
        self.assertEqual(status.readback_problem(self.broken, "T-08", 80, first, now), "no end")
        self.assertEqual(status.readback_problem(self.fixed, "T-08", 80, second, now), "")
        for wrong, said in ((("T-296", 80, second, now), "task"), (("T-08", 81, second, now), "task"),
                            (("T-08", 80, first, now), "base"),
                            (("T-08", 80, second, status.datetime(2027, 1, 2, 4, 0)), "end"),
                            (("T-08", 80, second, status.datetime(2027, 1, 1, 23, 0)), "end")):
            with self.subTest(wrong=wrong):
                self.assertIn(said, status.readback_problem(self.fixed, *wrong))

    # the real comments 8295520104 and 8295586284 as GitHub holds them, first lines only
    held = {"id": 8295520104, "created_at": "2027-01-02T01:15:15Z", "author_association": "OWNER",
            "body": ("[L-A04][CLAIM] L-A04（代 L-A08） T-08 gen=80 "
                     "base=7c247868a4bf404d391318a8eb6927ba1ded6701 until=2027-01-02T03:14Z"
                     "（丙：功能分支不得夾帶 status.py 產生區；L-A00 8295388183；父項仍 WAIT；"
                     "更正上一則寫壞的 CLAIM 8295515186）")}
    released = {"id": 8295586284, "created_at": "2027-01-02T01:19:03Z", "author_association": "OWNER",
                "body": ("[L-A04][RELEASE] T-08 gen=80 head=cb43794cbced6f22fecf03bc6525e4db0a39e8ff"
                         "（已送 L-A07；父項狀態不變）")}
    lock = {"claude/lock-T-08-g80"}

    def test_the_next_generation_and_no_second_lease(self) -> None:
        now = status.datetime(2027, 1, 2, 1, 30)
        terms = status.claim_terms
        self.assertEqual(terms(self.record, "T-08", "範圍", [self.held], self.lock, now),
                         ("T-08: already leased; release it first", 81))
        freed = [self.held, self.released]
        self.assertEqual(terms(self.record, "T-08", "範圍", freed, self.lock, now), ("", 81))
        self.assertEqual(terms(self.record, "T-08", "範圍", [], set(), now), ("", 1))
        self.assertEqual(terms(self.record, "T-05", "範圍", [], set(), now)[0], "T-05: 併入或取消")
        for note in ("逾時釋放後重領", "G-REL release 清單差額"):  # PR 411 audit, P2
            with self.subTest(note=note):
                self.assertIn("RELEASE", terms(self.record, "T-08", note, freed, self.lock, now)[0])

    def test_the_posted_line_must_hold_the_lease(self) -> None:
        now, line = status.datetime(2027, 1, 2, 1, 30), self.held["body"]
        base = "7c247868a4bf404d391318a8eb6927ba1ded6701"
        def problem(comments: list, locks: set) -> str:
            return status.posted_problem(line, "T-08", 80, base, comments, locks, now)
        self.assertEqual(problem([self.held], self.lock), "")
        self.assertIn("released", problem([self.held, self.released], self.lock))
        self.assertIn("old generation", problem([self.held], self.lock | {"claude/lock-T-08-g81"}))
        self.assertIn("without its lock", problem([self.held], set()))
        self.assertIn("no CLAIM", problem([], self.lock))

    def test_the_row_is_checked_before_the_lock_and_the_comment_is_read_back(self) -> None:
        """Static: nothing here may push or post."""
        source = (ROOT / "tools" / "status.py").read_text("utf-8")
        body = source.split("\ndef claim(")[1].split("\ndef ")[0]
        order = [body.index(step) for step in (
            "claim_terms(", "if refusal:", '"push"', '"-f"', "posted_problem(", "if problem:")]
        self.assertEqual(order, sorted(order))


class SubmitTest(unittest.TestCase):
    """L-A00 8307514544: handed in is written only of what the pull request really shows."""
    # pull request 426 as GitHub returned it, the fields that are read
    pull = {"state": "open", "title": "T-50：寬候選集的長搜尋也讓路（上限 700 萬列）",
            "head": {"ref": "claude/t83-limits",
                     "sha": "23806ba4f53d3f32395d2c5d7acf70b583f0d33f"}}
    head, branch = pull["head"]["sha"], pull["head"]["ref"]
    # the commit before it, pushed while the hook had refused the work; what git said then
    early = "2c30f08202f34e24fba9ec3210a3cd023456091c"
    left = " M DECISION_LOG.md\n M tests/unit/test_engine_solving.py"

    def test_committed_pushed_and_shown_or_not_handed_in(self) -> None:
        def problem(changes: str = "", branch: str = self.branch, head: str = self.head,
                    remote: str = self.head, task: str = "T-83") -> str:
            return status.submit_problem(task, changes, branch, head, remote, self.pull)

        self.assertEqual(problem(), "")                      # the task of the branch
        self.assertEqual(problem(task="T-50"), "")           # the one the title builds
        self.assertIn("is of T-31", problem(task="T-31"))    # a slip frees no other lease
        self.assertIn("not committed", problem(self.left, head=self.early, remote=self.early))
        self.assertIn("push first", problem(remote=self.early))
        self.assertIn("push first", problem(remote=""))  # the branch is not on GitHub
        self.assertIn("not open for this branch", problem(branch="claude/t83-multiplicity"))
        self.assertIn("does not show", problem(head=self.early, remote=self.early))
        closed = self.pull | {"state": "closed"}
        self.assertIn("not open", status.submit_problem(
            "T-83", "", self.branch, self.head, self.head, closed))

    def test_all_is_read_before_the_comment_and_again_after_it(self) -> None:
        """Static: nothing here may post."""
        source = (ROOT / "tools" / "status.py").read_text("utf-8")
        body = source.split("\ndef submit(")[1].split("\ndef ")[0]
        order = [body.index(step) for step in (
            "submit_problem(", "lease_problem(", "if problem or why:", '"-f"', "if not check_repo")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(status.submit("", "T-83", "Validation Failed"), 2)  # no number: no PR

    # the real comments 8306674649 and 8307718771, first lines only
    claimed = {"id": 8306674649, "created_at": "2027-01-02T12:19:57Z", "author_association": "OWNER",
               "body": ("[L-A04][CLAIM] L-A04（代 L-A02） T-31 gen=41 "
                        "base=21854673f605cfcd7f0de50ce8af734c9e0e6dd0 until=2027-01-02T14:18Z"
                        "（NAS 唯讀取證差額與 PR 261 備料差額盤點（L-A00 8306345108；不觸發、不升級））")}
    answered = {"id": 8307718771, "created_at": "2027-01-02T13:17:09Z", "author_association": "OWNER",
                "body": ("[L-A04][ACK] 補 8307501117、8307514544、8307524110：分線已確認。"
                         "會話「L-A04｜樂透工程總管」負責 T-31（含 owner_report 有界取證）、T-50／T-83"
                         "（含 PR 426 退修、D-119 回復註記）、g41／g45 RELEASE 補登；其回報 CLAIM "
                         "T-31 g41（至 14:18Z）、T-83 g45（至 14:19Z），現有 PR 426、428"
                         "（本會話未逐一核證）。本會話負責 T-35（g63）、T-08／CHECKPOINT。")}

    def test_an_answer_that_mentions_a_release_ends_no_lease(self) -> None:
        now, locks = status.datetime(2027, 1, 2, 13, 30), {"claude/lock-T-31-g41"}
        why, held = check_repo.lease_problem("T-31", [self.claimed, self.answered], locks, now)
        self.assertEqual((why, held), ("", self.claimed["body"]))
        for tags in ("[RELEASE]", "[ACK][RELEASE]"):  # its tag still ends it
            said = self.answered | {"body": self.answered["body"].replace("[ACK]", tags)}
            self.assertIn("released", check_repo.lease_problem(
                "T-31", [self.claimed, said], locks, now)[0])


class RulingsTest(unittest.TestCase):
    def test_no_comment_means_nothing_to_answer(self) -> None:
        self.assertEqual(status.unanswered([]), [])

    def test_only_a_hold_stops_a_merge(self) -> None:
        self.assertFalse(status.holds([]))
        for words in ("停併", "暫停併入", "暫停合併", "暫緩併入", "不得合併", "停止整合",
                      "暫停相關整合", "先不併"):
            self.assertTrue(status.HOLD.search(words), words)
        for words in ("一般通知", "併入後發布", "不要重拍。併入照舊"):
            self.assertFalse(status.HOLD.search(words), words)

    def test_the_markers_are_read_at_the_start_only(self) -> None:
        self.assertTrue(status.CHIEF.match("[L-A00｜"))
        self.assertTrue(status.ANSWER.match("[L-A04][ACK＋"))
        self.assertFalse(status.ANSWER.match("[L-A04][回報]"))
        self.assertFalse(status.CHIEF.match("[L-A04] 回覆 [L-A00]"))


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
                        "upload_guard.py", "stats_view.py", "main_stats_view.py", "profile.py",
                        "records.py", "app.py")),
                    "CHECKPOINT.md",
                    "src/lotto_studio/stats/main.py", "scripts/data_cli.py", "requirements.txt",
                    "deploy/nas/README.md", "tools/status.py", ".github/workflows/ci.yml",
                    "GOVERNANCE.md", "SPEC.md", "DECISION_LOG.md")),
                (status.CORE,)):
            with self.subTest(paths=paths):
                self.assertTrue(all((ROOT / path).is_file() for path in paths))
                self.assertEqual(status.risk(paths), level)

    def test_every_program_file_that_decides_numbers_or_moves_data_is_core(self) -> None:
        for folder in ("engine", "domain", "stats", "backtest", "data"):
            for path in (ROOT / "src/lotto_studio" / folder).rglob("*.py"):
                self.assertEqual(status.risk([path.relative_to(ROOT).as_posix()]), status.CORE)


class VerdictTest(unittest.TestCase):
    def said(self, head: str = PASSED, **changed: object) -> tuple[str, int]:
        """The real comments, with the same field of every one of them altered."""
        return status.verdicts([audit | changed for audit in AUDITS], head, "Wen-2027")

    def test_the_real_comments_say_what_happened(self) -> None:
        self.assertEqual(self.said(), ("PASS", 2))
        self.assertEqual(self.said(FAILED), ("FAIL", 2))

    def test_a_pass_needs_the_account_the_app_and_the_head(self) -> None:
        for changed in ({"performed_via_github_app": None},
                        {"performed_via_github_app": {"slug": "chatgpt-codex-connector"}},
                        {"user": {"login": ""}}, {"author_association": "NONE"}):
            with self.subTest(changed=changed):
                self.assertEqual(self.said(**changed)[0], "")
        passed = AUDITS[-1]
        unnamed = passed | {"body": passed["body"].replace("head ", "")}
        self.assertEqual(status.verdicts([unnamed], PASSED, "Wen-2027"), ("", 0))

    def test_a_fail_counts_from_wherever_the_owner_posted_it(self) -> None:
        self.assertEqual(self.said(FAILED, performed_via_github_app=None), ("FAIL", 2))


class EvidenceTest(unittest.TestCase):
    """One open row of a copy of the real record at RECORDED, set to READY, and what evidence
    does."""

    def setUp(self) -> None:
        text = git("show", f"{RECORDED}:{status.NAME}")
        head = self.head = RECORDED
        row = next(line for line in text.splitlines()
                   if re.match(r"\| T-\d+ \|", line) and "| 依賴：無。" in line
                   and len(check_repo.cells(line)) == 11)
        self.task = check_repo.cells(row)[0]
        altered = status.replaced(text.replace(row, self.with_state(row, "READY"), 1),
                                  status.table([], [], head))
        self.text = status.replaced(status.shown(altered, set(), {})[0],  # no lease: no LEASED
                                    status.table([], [], head))

    @staticmethod
    def with_state(row: str, state: str) -> str:
        parts = row.split("|")
        parts[7] = f" {state} "
        return "|".join(parts)

    def row(self, text: str) -> str:
        return re.search(rf"(?m)^\| {self.task} \|.*$", text)[0]

    def run_on(self, text: str, leased: bool = False, pull: str = "") -> str:
        """One run of the tool: the rows, then the generated part that remembers them."""
        new, changes, landed = status.shown(text, {self.task} if leased else set(),
                                            {self.task: pull} if pull else {})
        return status.replaced(new, status.table([], [], self.head, changes, landed))

    def cell(self, text: str) -> str:
        return check_repo.cells(self.row(text))[6]

    def test_evidence_is_shown_repeatably_and_undone_without_it(self) -> None:
        for leased, pull, shown in ((True, "", "LEASED"), (False, "REVIEW", "REVIEW"),
                                    (False, "REWORK", "REWORK"), (True, "REWORK", "LEASED")):
            with self.subTest(leased=leased, pull=pull):
                once = self.run_on(self.text, leased, pull)
                self.assertEqual(self.cell(once), shown)
                self.assertEqual(self.run_on(once, leased, pull), once)
                self.assertEqual(self.run_on(once), self.run_on(self.text))
        self.assertEqual(self.cell(self.run_on(self.text)), "READY")

    def test_what_a_person_writes_is_kept(self) -> None:
        for state in ("BLOCKED", "WAIT"):
            with self.subTest(state=state):
                text = self.text.replace(self.row(self.text),
                                         self.with_state(self.row(self.text), state))
                self.assertEqual(self.cell(self.run_on(text, True, "REVIEW")), state)
        once = self.run_on(self.text, True)
        by_hand = once.replace(self.row(once), self.with_state(self.row(once), "REWORK"))
        self.assertEqual(self.cell(self.run_on(by_hand)), "REWORK")
        self.assertEqual(self.cell(self.run_on(self.run_on(by_hand, True))), "REWORK")
        stale = self.text.replace(self.row(self.text),
                                  self.with_state(self.row(self.text), "LEASED"))
        self.assertEqual(self.cell(self.run_on(stale)), "READY")  # no lease, no LEASED

    def test_only_what_can_be_taken_is_counted(self) -> None:
        def count(text: str, name: str) -> int:
            return int(re.search(rf"{name} (\d+)", check_repo.check_tasks(text)[1])[1])

        free, waiting = count(self.text, "可領 READY"), count(self.text, "待審")
        self.assertEqual(count(self.run_on(self.text, leased=True), "可領 READY"), free - 1)
        submitted = self.run_on(self.text, pull="REVIEW")
        self.assertEqual((count(submitted, "可領 READY"), count(submitted, "待審")),
                         (free - 1, waiting + 1))
        landed = status.replaced(self.text, status.table([], [], self.head, (), [self.task]))
        self.assertEqual(count(landed, "可領 READY"), free - 1)
        self.assertEqual(count(landed, "併入紀錄待核對"), 1)

    def test_the_ready_tasks_that_next_already_names_are_listed(self) -> None:
        text = git("show", f"{RECORDED}:{status.NAME}")
        merged = status.merged_tasks(git("log", "--format=%s", RECORDED).splitlines())
        landed = status.shown(text, set(), {}, merged)[2]
        self.assertEqual(landed, ["T-87", "T-91", "T-92", "T-98", "T-99", "T-103"])
        self.assertIn(f"{check_repo.LANDED}{'、'.join(landed)}。",
                      status.table([], [], self.head, (), landed).splitlines())
        # leased or under review is not READY, so it is not listed
        self.assertEqual(status.shown(text, {"T-87"}, {"T-91": "REVIEW"}, merged)[2], landed[2:])


class NamedTest(unittest.TestCase):
    def setUp(self) -> None:
        self.subjects = git("log", "--format=%s", "HEAD").splitlines()

    def subject(self, number: int) -> str:
        found = [line for line in self.subjects if line.endswith(f"(#{number})")]
        self.assertEqual(len(found), 1, number)
        return found[0]

    def test_titles_branches_and_commits_as_they_really_were(self) -> None:
        self.assertEqual(status.named("引擎限制的可執行檢查（T-92）", "claude/t92-engine"), ["T-92"])
        self.assertEqual(status.named("佇列補深 T-99～T-104（D-111）", "claude/t08-queue2"), [])
        self.assertEqual(status.named("Temporary passkey PRF feasibility probe (off by default)",
                                      "claude/t35-probe"), ["T-35"])
        for number, tasks in ((280, {"T-91"}), (281, set())):
            self.assertEqual(status.merged_tasks([self.subject(number)]), tasks)

    def test_what_a_title_builds_counts(self) -> None:
        for number, *tasks in ((243, "T-31"), (181, "T-84"), (262, "T-83"), (297, "T-99", "T-103"),
                               (299, "T-105"), (134, "T-08"), (136, "T-31", "T-57"),
                               (304, "T-97", "T-104", "T-110", "T-113")):
            with self.subTest(number=number):
                self.assertEqual(status.named(self.subject(number)), list(tasks))

    def test_a_task_a_title_only_mentions_does_not_count(self) -> None:
        for number, branch, *tasks in (
                (205, "claude/t86-d104-g4", "T-86"), (193, "claude/t31-released-g22", "T-31"),
                (141, "claude/t57-task-name-g3", "T-57"), (103, "claude/t41-accept", "T-41"),
                (89, "claude/records-post-88")):
            with self.subTest(number=number):
                self.assertEqual(status.named(self.subject(number), branch), list(tasks))
        self.assertEqual(status.merged_tasks([self.subject(186)]), set())
        # a copy of a real subject, its closing item altered into a remark about the task
        altered = self.subject(293).replace("（T-92）", "（T-92 實測）")
        self.assertNotEqual(altered, self.subject(293))
        self.assertEqual(status.named(altered), [])
        self.assertIn("T-92", status.hint(293, altered))

    def test_a_mention_that_does_not_count_gets_a_hint(self) -> None:
        for number in (297, 304):  # every task the title names is counted: nothing to say
            self.assertEqual(status.hint(number, self.subject(number)), "")
        said = status.hint(186, self.subject(186))
        self.assertIn("PR 186 標題提到但不計：T-84、T-85", said)
        # its branch says T-86, so only the other mention is left
        said = status.hint(205, self.subject(205), "claude/t86-d104-g4")
        self.assertIn("T-02", said)
        self.assertNotIn("T-86", said)


class TextTest(unittest.TestCase):
    def test_the_real_record_has_the_part(self) -> None:
        text = (ROOT / status.NAME).read_text(encoding="utf-8")
        self.assertNotIn(status.START, status.replaced(text, ""))  # raises unless marked once

    def test_only_the_marked_part_of_the_real_record_is_replaced(self) -> None:
        text = (ROOT / status.NAME).read_text(encoding="utf-8")
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                              capture_output=True, text=True).stdout.strip()
        new = status.replaced(text, status.table([], [], head))
        self.assertEqual(status.replaced(new, ""), status.replaced(text, ""))
        self.assertEqual(status.replaced(new, status.table([], [], head)), new)

# Lines really written: the release list of PR 382, and the scan line added to PR 389 later
# (issuecomment 8268410041).
ASKED_SCAN = "- 秘密掃描：請 L-A07 依差異覆核；未新增資料或金鑰類檔案。"
ASKED = "\n".join((
    "- 資料權利依據：不變（不新增資料、來源或傳輸目的地）。",
    ASKED_SCAN,
    "- 前版 `main`：`506baab0d783ada38b81b4d2523dd6774c1d056f`；回復方式：還原 PR 回到該版，或停用 APP。"))
SCANNED = "- **秘密掃描：通過**。同一範圍全部新增行（1705 行）套 `tools/check_repo.py` 的秘密樣式與私有位址樣式，0 項"


class ReleasePullTest(unittest.TestCase):
    """Static: a release into main is listed, but `--merge` still takes next only."""

    def test_the_listing_takes_both_bases_and_merging_only_next(self) -> None:
        self.assertIn('ours(pull, ("next", "main"))', inspect.getsource(status.pulls))
        self.assertIn("if not ours(pull):", inspect.getsource(status.merge))
        self.assertEqual(inspect.signature(status.ours).parameters["bases"].default, ("next",))

    def test_a_release_body_needs_this_head_and_its_ci_result(self) -> None:
        gap, passed = status.release_gap, ["success"]
        self.assertEqual(gap("main", AUDITED, RELEASED, passed), "")
        wanted = f"受審 head `{RELEASED}`；CI `repo-gate` success"
        for body in (OPENING, "", None):  # the snapshot named is not the audited head
            self.assertEqual(gap("main", body, RELEASED, passed), wanted)
        # written for another head, or for another CI result than GitHub holds
        self.assertTrue(gap("main", AUDITED, SNAPSHOT, passed))
        for checks in ([], [None], ["failure"]):
            self.assertTrue(gap("main", AUDITED, RELEASED, checks))
        self.assertEqual(gap("next", OPENING, RELEASED, passed), "")  # only a release

    def test_a_release_without_the_line_is_not_shown_as_mergeable(self) -> None:
        self.assertEqual(status.state(status.CORE, ["success"], "PASS", True, False), "REVIEW")
        source = inspect.getsource(status.pull_row)
        self.assertIn('release_gap(pull["base"]["ref"], single["body"], head, checks)', source)
        self.assertIn('single["mergeable"], not (missing or lacking))', source)
        self.assertIn('list_gap(pull["base"]["ref"], single["body"])', source)

    def test_every_hand_written_item_of_the_release_list_needs_a_result(self) -> None:
        template = (status.ROOT / ".github" / "pull_request_template.md").read_text("utf-8")
        every = [name for name, _ in status.LISTED]
        self.assertEqual(status.list_gap("main", template), every)  # unfilled
        self.assertEqual(status.list_gap("main", None), every)
        self.assertEqual(status.list_gap("next", None), [])  # only a release
        # the lines PR 376 and 382 really carried: a request is not a scan result
        self.assertEqual(status.list_gap("main", ASKED), ["秘密掃描：通過"])
        # the same list with the line PR 389 was completed with afterwards
        complete = ASKED.replace(ASKED_SCAN, SCANNED)
        self.assertEqual(status.list_gap("main", complete), [])
        rights, scan, back = complete.split("\n")
        sha, how = back.split("；")
        request = ASKED_SCAN.split("：", 1)[1]  # the request really written, in other places
        for name, without in (
                ("資料權利依據", (scan, back)), ("秘密掃描：通過", (rights, back)),
                ("前版 `main` SHA", (rights, scan, "- " + how)), ("回復方式", (rights, scan, sha)),
                ("資料權利依據", ("- 資料權利依據：" + request, scan, back)),
                ("回復方式", (rights, scan, f"{sha}；回復方式：{request}")),
                # L-A00 8268811774: each of these was accepted
                ("秘密掃描：通過", (rights, "- 秘密掃描：通過？待核", back)),
                ("資料權利依據", ("- 資料權利依據：？", scan, back))):
            with self.subTest(lacking=name, body=without[0][:20]):
                self.assertEqual(status.list_gap("main", "\n".join(without)), [name])
        for hidden in (f"<!--\n{complete}\n-->", f"<!--\n{complete}"):  # not shown on the page
            self.assertEqual(status.list_gap("main", hidden), every)


# Pull request 396 (into main), as GitHub returned it: its head and, from its body, the line
# tools/status.py printed and the hand-written release list.
HEAD396 = "07c738c26d6b0ecbcc7cbb729f805b4913a60e47"
LINE396 = f"受審 head `{HEAD396}`；CI `repo-gate` success"
RIGHTS396 = ("- 資料權利依據：不變；`main` 到本 head 的出貨程式差異（`daily.py`、`panel.py`、`texts.py`）"
             "沒有新的資料來源、對外請求或傳輸目的地，相依未變。")
SCAN396 = ("- 秘密掃描：通過（逐行套 `tools/check_repo.py` 秘密樣式與私有位址樣式，新增 157 行 0 項；"
           "無新增檔案）。GitHub 警示清單 API 本通道不可讀（NV）。")
BACK396 = ("- 前版 `main`：`20cee98878eaacf4d3b5e1d50b92b8da17538575`；"
           "回復方式：以 revert 合併提交回復（不改寫歷史），或停用 APP。")
BODY396 = "\n".join(("## 發布清單", LINE396, RIGHTS396, SCAN396, BACK396, "## 未驗項"))


class VisibleListTest(unittest.TestCase):
    """L-A00 8274062238: both release checks read only what the page shows as text."""

    def gaps(self, body: str) -> tuple[str, list[str]]:
        return (status.release_gap("main", body, HEAD396, ["success"]),
                status.list_gap("main", body))

    def test_the_real_list_passes_however_its_lines_end(self) -> None:
        for end in ("\n", "\r\n"):
            self.assertEqual(self.gaps(BODY396.replace("\n", end)), ("", []))
        bare = SCAN396[:SCAN396.index("（")]  # the scan line cut after its result
        self.assertEqual(self.gaps(BODY396.replace(SCAN396, bare).replace("\n", "\r\n")), ("", []))

    def test_the_head_line_counts_only_where_the_page_shows_it(self) -> None:
        every = [name for name, _ in status.LISTED]
        closed = (f"<!--{LINE396}-->", f"<!--\n{LINE396}\n-->", f"```\n{LINE396}\n```",
                  f"~~~text\n{LINE396}\n~~~", f"````\n```\n{LINE396}\n````",
                  f"> ```\n> {LINE396}\n> ```", f"- ```\n  {LINE396}\n  ```",
                  f"- ```\n  > {LINE396}\n  ```", f"- - ```\n    {LINE396}\n    ```",
                  f"\n    {LINE396}", f"\n\t{LINE396}", f"<pre>{LINE396}</pre>",
                  f"<PRE>\n{LINE396}\n</PRE >")
        unclosed = (f"<!--\n{LINE396}", f"```\n{LINE396}", f"~~~\n{LINE396}",
                    f"<pre>\n{LINE396}")  # to the end
        for bodies, lacking in ((closed, []), (unclosed, every)):
            for hidden in bodies:
                with self.subTest(hidden=hidden[:12]):
                    self.assertEqual(self.gaps(BODY396.replace(LINE396, hidden)),
                                     (LINE396, lacking))

    def test_the_hand_written_items_in_a_code_block_are_not_a_list(self) -> None:
        items, every = "\n".join((RIGHTS396, SCAN396, BACK396)), [n for n, _ in status.LISTED]
        for hidden in (f"```\n{items}\n```", f"~~~\n{items}", f"<!--\n{items}"):
            with self.subTest(hidden=hidden[:4]):
                self.assertEqual(self.gaps(BODY396.replace(items, hidden))[1], every)

    def test_code_and_comment_marks_that_hide_nothing_are_left_alone(self) -> None:
        for before in ("`<!--`", "`<pre>`", "<pre>```</pre>", "``` `<!--` ```", "<!-- ``` -->", "```\n<!--\n```",
                       "- ```\n  <!--\n"):  # the last one ends with its list item
            with self.subTest(before=before):
                self.assertEqual(self.gaps(f"{before}\n{BODY396}"), ("", []))
        indented = BODY396.replace("；回復方式", "；\n    回復方式")  # the item runs on
        self.assertEqual(self.gaps(indented), ("", []))

    def test_emphasis_does_not_make_a_placeholder_a_result(self) -> None:
        value = RIGHTS396.split("：", 1)[1]
        for asked in ("**請**覆核", "**請覆核**", "*待*核", "`NV`"):
            with self.subTest(asked=asked):
                self.assertEqual(self.gaps(BODY396.replace(value, asked))[1], ["資料權利依據"])
        scan = BODY396.replace("通過（逐行套", "通過（**請**覆核：逐行套")
        self.assertEqual(self.gaps(scan)[1], ["秘密掃描：通過"])
        self.assertEqual(self.gaps(BODY396.replace(value, f"**{value}**"))[1], [])


class MergeReadyTest(unittest.TestCase):
    """A passed audit is not enough: the head also needs a green check and no conflict."""

    def test_a_conflict_or_an_unknown_answer_is_never_ready(self) -> None:
        passed = (["success"], "PASS")
        self.assertEqual(status.state(status.CORE, *passed, True), "MERGE_READY")
        self.assertEqual(status.state(status.CORE, *passed, False), "REWORK")
        self.assertEqual(status.state(status.CORE, *passed, None), "REVIEW")
        self.assertEqual(status.state(status.CORE, [], "PASS", True), "REVIEW")
        self.assertIn('single["mergeable"]', inspect.getsource(status.pull_row))


if __name__ == "__main__":
    unittest.main()

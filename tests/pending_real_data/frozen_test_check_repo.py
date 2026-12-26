"""Tests for the repository gate and CI setup. No input is shaped like a draw (D-089)."""
from __future__ import annotations

import hashlib
import io
import re
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from importlib import metadata
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import check_repo  # noqa: E402


class GateTest(unittest.TestCase):
    def check(self, rel: str, content: bytes) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            return check_repo.check_file(Path(tmp), path)

    def test_rejects_disallowed_files(self) -> None:
        for rel in ("a.csv", "a.json", "a.txt", "a.pkl", "data/x.py",
                    ".env.local", ".ENV", "Secrets.toml", "id_rsa"):
            with self.subTest(rel=rel):
                self.assertTrue(self.check(rel, b"x"))

    def test_rejects_secret_shapes(self) -> None:
        samples = ("ghp_" + "a" * 36, "AIza" + "b" * 35, "pass" + 'word = "' + "c" * 16 + '"')
        for sample in samples:
            with self.subTest(sample=sample[:4]):
                self.assertTrue(self.check("s.md", sample.encode()))

    def test_unquoted_config_and_url_secrets(self) -> None:
        value = "e" * 20
        for rel, body in (("c.yml", "api_" + "key: " + value),
                          ("c.yaml", "  - DB_PASS" + "WORD: " + value),
                          ("c.toml", "tok" + "en = " + value),
                          ("u.md", "https://h.example/x?api_" + "key=" + value),
                          ("u.py", 'URL = "https://h.example/x?a=1&tok' + 'en=' + value + '"')):
            with self.subTest(rel=rel):
                self.assertTrue(self.check(rel, body.encode()))
        for rel, body in (("ok.yml", "tok" + "en: ${{ secrets.NAME_OF_SECRET }}"),
                          ("ok.py", "tok" + "en = load_value_from_environment()"),
                          ("ok.md", "https://h.example/x?api_" + "key=<KEY>")):
            with self.subTest(rel=rel):
                self.assertEqual(self.check(rel, body.encode()), [])

    def test_unquoted_prefixes_still_match(self) -> None:
        value = "e" * 20
        for prefix in ("", "  ", "- ", "  - ", "- - ", "-", "--- ", "\t-\t", "x.y-", "tokenizer."):
            with self.subTest(prefix=prefix):
                self.assertTrue(self.check("p.yml", (prefix + "pass" + "word: " + value).encode()))
        self.assertEqual(self.check("ok.yml", ("- - name: " + value).encode()), [])

    def test_long_lines_are_checked_in_linear_time(self) -> None:
        for name, body in (("dashes", "-" * 40_000), ("spaced", "- " * 20_000),
                           ("keywords", "tok" "en" * 8_000), ("indent", " " * 40_000)):
            with self.subTest(name=name):
                start = time.perf_counter()
                self.assertEqual(self.check("long.yml", body.encode()), [])
                self.assertLess(time.perf_counter() - start, 5.0)

    def test_url_credentials(self) -> None:
        value = "f" * 16
        bad = (("u.md", "https://user:" + value + "@h.example/x"),
               ("u.py", 'DSN = "redis://:' + value + '@h.example:6379"'),
               ("u.yml", "url: postgres://admin:p" + "w@h.example/db"),
               ("requirements.txt", "--extra-index-url https://user:" + value + "@h.example/simple"),
               ("requirements.txt", "pkg @ git+https://" + value + "@h.example/o/r.git"),
               ("requirements.txt", "--index-url HTTPS://user:$" + value + "@h.example/simple"),
               ("uv.lock", 'url = "https://' + value + '@h.example/a.whl"'),
               ("packages.txt", "http://" + value + "@h.example"))
        for rel, body in bad:
            with self.subTest(bad=body[:24], rel=rel):
                self.assertTrue(self.check(rel, body.encode()))
        good = (("u.md", "https://user:<password>@h.example https://user:${PASSWORD}@h.example"),
                ("u.py", 'URL = f"https://{user}:{password}@h.example"'),
                ("u.md", "https://h.example:8080/a@b mailto:a@h.example git@h.example:o/r.git"),
                ("requirements.txt", "--index-url https://${PIP_USER}:${PIP_PASS}@h.example/simple"),
                ("requirements.txt", "--index-url https://${PIP_TOKEN}@h.example/simple"),
                ("requirements.txt", "pkg @ git+https://h.example/o/r.git@v1.0"),
                ("requirements.txt", "pkg @ git+ssh://git@h.example/o/r.git"))
        for rel, body in good:
            with self.subTest(good=body[:40]):
                self.assertEqual(self.check(rel, body.encode()), [])

    def test_bare_session_id_and_case_variants(self) -> None:
        token = "01Ab" * 6
        bad = ("session_" + token, "SESSION_" + token.upper(), "Session_" + token,
               "cse_" + token, "see%2Fsession_" + token,
               "https://Claude.AI/Code/" + "Session_" + "0" * 12,
               "HTTPS://CLAUDE.AI/CODE/" + "SESSION_" + token)
        for sample in bad:
            with self.subTest(bad=sample[:20]):
                self.assertTrue(self.check("i.md", sample.encode()))
                self.assertTrue(check_repo.scan_messages("a" * 40 + "\nmsg " + sample + "\0"))
        good = ("st.session_state", "session_statistics_handler", "session_" + "a" * 24,
                "session_" + "1" * 8, "https://claude.ai/code", "session_01XXXX")
        for sample in good:
            with self.subTest(good=sample):
                self.assertEqual(self.check("i.md", sample.encode()), [])
                self.assertEqual(check_repo.scan_messages("a" * 40 + "\n" + sample + "\0"), [])

    def test_commit_history_is_scanned_below_head(self) -> None:
        bad = "session_" + "01Ab" * 6
        with tempfile.TemporaryDirectory() as tmp:
            def git(*args: str) -> None:
                subprocess.run(
                    ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                     "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                    cwd=tmp, check=True, capture_output=True, timeout=60)

            git("init", "-q")
            git("commit", "-q", "--allow-empty", "-m", "clean root")
            self.assertEqual(check_repo.scan_messages(check_repo.commit_log(Path(tmp))), [])
            git("commit", "-q", "--allow-empty", "-m", "subject", "-m", "body " + bad)
            git("commit", "-q", "--allow-empty", "-m", "clean head")
            errors = check_repo.scan_messages(check_repo.commit_log(Path(tmp)))
            self.assertEqual(len(errors), 1)

    def test_main_reports_commit_messages(self) -> None:
        log = "a" * 40 + "\nsession_" + "01Ab" * 6 + "\0"
        out = io.StringIO()
        with mock.patch.object(check_repo, "commit_log", return_value=log), redirect_stdout(out):
            self.assertEqual(check_repo.main(), 1)
        self.assertIn("commit aaaaaaa: session link or ID in message", out.getvalue())

    def test_quoted_key_and_session_link(self) -> None:
        self.assertTrue(self.check("k.md", ('{"api_' + 'key": "' + "d" * 32 + '"}').encode()))
        link = "https://claude.ai/code/" + "session_" + "0" * 12
        self.assertTrue(self.check("u.md", link.encode()))
        self.assertTrue(check_repo.scan_messages("a" * 40 + "\nmsg " + link + "\0"))
        known = next(iter(check_repo.KNOWN_LINK_COMMITS))
        self.assertEqual(check_repo.scan_messages(known + "\n" + link + "\0"), [])
        self.assertEqual(check_repo.scan_messages(""), [])

    def test_settings(self) -> None:
        good = '{"permissions":{"deny":["mcp__Gemini","mcp__Zapier"]},"attribution":{"sessionUrl":false}}'
        for body, ok in ((good, True), (good.replace("false", "true"), False),
                         (good.replace('"mcp__Zapier"', '"x"'), False), ("[]", False), ("", False)):
            with self.subTest(body=body[:30]), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / ".claude").mkdir()
                (Path(tmp) / ".claude" / "settings.json").write_text(body, encoding="utf-8")
                self.assertEqual(check_repo.check_settings(Path(tmp)) == [], ok)

    def test_links(self) -> None:
        for bad in (b"[a](missing.md)", b'[a](missing.md "t")', b"[a](<missing.md>)", b"[a](../x.md)"):
            with self.subTest(bad=bad):
                self.assertTrue(self.check("l.md", bad))
        self.assertEqual(self.check("ok.md", b"```\n[a](missing.md)\n```\n[b](#c)\n"), [])

    def test_limits_and_encoding(self) -> None:
        self.assertTrue(self.check("CHECKPOINT.md", b"x\n" * 121))
        self.assertTrue(self.check("big.md", b"x" * 200_001))
        self.assertTrue(self.check("bin.md", b"\xff\xfe"))
        self.assertEqual(self.check("empty.md", b""), [])


class TaskRecordTest(unittest.TestCase):
    """Abstract tasks: only the form of the record is under test."""

    BLOCKED = "依賴：無。原因：甲。解除：乙。方案：丙。下一步：丁。"

    def record(self, *tasks: tuple[str, str, str], done: str = "T-01、T-02",
               leases: tuple[str, ...] = (), extra: str = "", last: str = "") -> str:
        rows = "\n".join(f"| {t} | M1 | P1 | D0 | 名稱 | L-A02 | {state} | {needs} | 路徑 | 驗收 | 否 |"
                         for t, state, needs in tasks)
        held = "\n".join(f"| {t} | g1 | 時間 | 心跳 | 0 |" for t in leases)
        last = last or max(["T-03", *(t for t, _, _ in tasks)])
        text = (f"## 任務池\n{check_repo.STATS}\n任務編號：T-01～{last}。\n{extra}\n\n| ID | M |\n|---|---|\n{rows}\n"
                f"## 施工中紀錄\n| ID | 鎖 |\n|---|---|\n{held}\n"
                f"## 已完成\n| M | 任務 |\n|---|---|\n| M0 | {done} |\n| 併入或取消 | T-03 |\n")
        return text.replace(check_repo.STATS, check_repo.check_tasks(text)[1])

    def errors(self, *tasks: tuple[str, str, str], **more: object) -> str:
        return "\n".join(check_repo.check_tasks(self.record(*tasks, **more))[0])

    def test_a_consistent_record_passes_and_is_counted(self) -> None:
        text = self.record(("T-04", "BLOCKED", self.BLOCKED), ("T-05", "WAIT", "依賴：T-01、T-04。"),
                           ("T-06", "LEASED", "依賴：T-02。"), ("T-07", "WAIT", "依賴：無。條件：來源。"),
                           ("T-08", "REVIEW", "依賴：無。"), leases=("T-06", "T-05"))
        errors, stats = check_repo.check_tasks(text)
        self.assertEqual(errors, [])
        for part in ("DONE 2、LEASED 1、REWORK 0、REVIEW 1、READY 0、WAIT 2、BLOCKED 1",
                     "有效 7（另併入或取消 1）", "28.6%", "待審（任務與 PR 去重）1、MERGE_READY 0"):
            self.assertIn(part, stats)

    def test_pull_requests_count_as_review_once_per_task(self) -> None:
        text = self.record(("T-04", "REVIEW", "依賴：無。"), ("T-05", "BLOCKED", self.BLOCKED))
        rows = "".join(f"| PR {n} | {task} | 核心 | {state} | 時間 | 0 |\n" for n, task, state in (
            (1, "T-04", "REVIEW"), (2, "T-05", "REVIEW"), (3, "—", "REVIEW"),
            (4, "T-05", "MERGE_READY"), (5, "T-05", "REWORK")))
        stats = check_repo.check_tasks(text.replace("## 已完成", rows + "## 已完成"))[1]
        self.assertIn("待審（任務與 PR 去重）3、MERGE_READY 1", stats)
        self.assertIn("REVIEW 1、", stats)  # the tasks themselves are counted as before

    def test_every_inconsistency_is_found(self) -> None:
        ready = ("T-04", "READY", "依賴：無。")
        for message, tasks, more in (
                ("more than once", (ready, ready), {}),
                ("more than once", (("T-02", "READY", "依賴：無。"),), {}),
                ("more than once", (ready,), {"done": "T-01、T-02、T-01"}),
                ("not allowed here", (("T-04", "OPEN", "依賴：無。"),), {}),
                ("not allowed here", (("T-04", "DONE", "依賴：無。"),), {}),
                ("does not start with", (("T-04", "WAIT", "T-01"),), {}),
                ("T-09, which is not", (("T-04", "WAIT", "依賴：T-09。"),), {}),
                ("T-03, which is not", (("T-04", "WAIT", "依賴：T-03。"),), {}),
                ("T-05 is not DONE", (("T-04", "READY", "依賴：T-05。"),
                                      ("T-05", "READY", "依賴：無。")), {}),
                ("depends on itself", (("T-04", "WAIT", "依賴：T-05。"),
                                       ("T-05", "WAIT", "依賴：T-04。")), {}),
                ("WAIT for nothing", (("T-04", "WAIT", "依賴：T-01。"),), {}),
                ("T-04: missing", (("T-05", "READY", "依賴：無。"),), {}),
                ("T-05: missing", (ready,), {"last": "T-05"}),  # the last one was deleted
                ("T-04: beyond", (ready,), {"last": "T-03"}),
                ("needs one line", (ready,), {"last": "甲"}),
                ("needs one line", (ready,), {"extra": "任務編號：T-01～T-04"}),
                ("LEASED without a lease", (("T-04", "LEASED", "依賴：無。"),), {}),
                ("REVIEW holds no lease", (("T-04", "REVIEW", "依賴：無。"),), {"leases": ("T-04",)}),
                ("leased but not open", (ready,), {"leases": ("T-01",)}),
                ("one task twice", (ready,), {"leases": ("T-04", "T-04")}),
                *(("typed task count", (ready,), {"extra": extra}) for extra in (
                    "目前 DONE 2、READY 1", "完成率 99%", "完成率：約 99%", "已完成 79 項", "61 DONE",
                    "7 項 `BLOCKED`", "### DONE 79", "| 甲 | DONE 79 |", "任務共 82 號")),
                ("typed task count", (("T-04", "WAIT", "依賴：無。條件：甲，DONE 79。"),), {}),
                ("BLOCKED without 方案", (("T-04", "BLOCKED", self.BLOCKED.replace("丙", "—")),), {}),
                *((f"BLOCKED without {name}", (("T-04", "BLOCKED", self.BLOCKED.replace(cut, "")),), {})
                  for name, cut in (("原因", "原因：甲。"), ("解除", "解除：乙。"),
                                    ("方案", "丙"), ("下一步", "下一步：丁。")))):
            with self.subTest(message=message, tasks=tasks):
                self.assertIn(message, self.errors(*tasks, **more))

    def test_wrong_row_shape_and_nobody_responsible(self) -> None:
        text = self.record(("T-04", "READY", "依賴：無。"))
        for old, new, message in (("| 否 |", "|", "10 columns"), ("L-A02", "待定", "nobody")):
            with self.subTest(message=message):
                self.assertIn(message, "\n".join(check_repo.check_tasks(text.replace(old, new))[0]))

    def test_counts_are_written_by_the_tool_only(self) -> None:
        text = self.record(("T-04", "READY", "依賴：無。"))
        stale = text.replace("| READY |", "| WAIT |").replace("依賴：無。", "依賴：無。條件：甲。")
        self.assertIn("counts do not match", "\n".join(check_repo.check_tasks(stale)[0]))
        self.assertIn("counts do not match", "\n".join(check_repo.check_tasks("")[0]))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.md"
            path.write_text(stale, encoding="utf-8")
            check_repo.write_stats(path)
            self.assertEqual(check_repo.check_tasks(path.read_text(encoding="utf-8"))[0], [])

    def test_the_real_record_is_consistent_and_no_task_can_vanish(self) -> None:
        text = (ROOT / "CHECKPOINT.md").read_text(encoding="utf-8")
        self.assertEqual(check_repo.check_tasks(text)[0], [])
        last = check_repo.LAST_TASK.search(text)[1]
        head, tail = text.split("## 已完成", 1)
        cut = head + "## 已完成" + tail.replace(f"T-{last}、", "", 1)
        self.assertNotEqual(cut, text)
        self.assertIn(f"T-{last}: missing", "\n".join(check_repo.check_tasks(cut)[0]))


class LeaseTest(unittest.TestCase):
    NOW = datetime(2030, 1, 1, 12, 0)
    LOCKS = {"claude/lock-T-04-g1", "claude/lock-T-04-g2"}

    CLAIM = "[L-A04][CLAIM] L-A06 T-04 gen=2 base=abc until=2030-01-01T12:01Z"

    def problem(self, *lines: str, locks: set[str] = LOCKS, author: str = "OWNER") -> str:
        """The problem, or the line of the CLAIM that holds T-04."""
        comments = [{"created_at": f"2030-01-01T10:{n:02d}:00Z", "author_association": author,
                     "body": line + "\nT-04 gen=9 只有首行算數"} for n, line in enumerate(lines, 1)]
        problem, held = check_repo.lease_problem("T-04", comments[::-1], locks, self.NOW)
        self.assertNotEqual(bool(problem), bool(held))
        return problem or held

    def test_only_an_open_claim_with_a_lock_counts(self) -> None:
        claim = self.CLAIM
        for lines in ((claim,), ("[L-A04][RELEASE] T-04 g1：送審", claim),
                      (claim, "[L-A04][RELEASE] T-05 gen=2"), (claim, "[L-A04][RELEASE] T-040 g2"),
                      (claim, claim)):  # renewed
            with self.subTest(lines=lines):
                self.assertEqual(self.problem(*lines), claim)
        for message, lines, more in (
                ("no CLAIM", (), {}), ("no CLAIM", (claim,), {"author": "NONE"}),
                ("no CLAIM", (claim.replace("T-04", "T-040"),), {}),
                ("no CLAIM", (claim.replace("[CLAIM]", "[缺失紀錄] CLAIM"),), {}),
                ("expired", (claim.replace("12:01", "12:00"),), {}),
                ("names no end", (claim.split(" until")[0],), {}),
                ("longer than", (claim.replace("12:01", "12:02"),), {}),
                ("longer than", (claim.replace("2030", "2099"),), {}),
                ("without its lock", (claim,), {"locks": {"claude/lock-T-04-g1"}}),
                ("old generation", (claim,), {"locks": self.LOCKS | {"claude/lock-T-04-g10"}})):
            with self.subTest(message=message, lines=lines):
                self.assertIn(message, self.problem(*lines, **more))

    def test_every_way_a_release_was_written_ends_the_lease(self) -> None:
        # The first lines are the forms found in this repository's issues.
        for line in ("RELEASE gen=2 task=T-04 lock=x", "[L-A04] RELEASE T-04：已交付",
                     "[L-A04][RELEASE] T-05、T-04 g1", "\n[L-A04][RELEASE] t-04", "[L-A04] T-04 已釋放",
                     "[L-A06][RELEASE] T-04 gen=2 head=abc", "[L-A04][RELEASE] T-04 g2：送審",
                     "[L-A04] RELEASE T-04 g2：已交付", "[L-A08 研究][T-04｜方案][RELEASE T-04 g2]",
                     "[L-A04][CLAIM／RELEASE] T-04 g2（L-A02）", "[L-A04][release] T-04"):
            with self.subTest(line=line):
                self.assertIn("released", self.problem(self.CLAIM, line))
                self.assertIn("released", self.problem(self.CLAIM, line, self.CLAIM))  # not brought back
                same_second = [{"created_at": "2030-01-01T10:01:00Z", "author_association": "OWNER",
                                "id": n, "body": body} for n, body in ((2, line), (1, self.CLAIM))]
                self.assertIn("released", check_repo.lease_problem(
                    "T-04", same_second, self.LOCKS, self.NOW)[0])
        line = "[L-A04][RELEASE] T-04 gen=2"
        old = self.CLAIM.replace("gen=2", "gen=1")
        self.assertIn("old generation", self.problem(self.CLAIM, line, old))

    def test_what_cannot_be_confirmed_is_not_a_lease(self) -> None:
        def answers(command: tuple[str, ...], **_: object) -> mock.Mock:
            if command[0] == "gh":
                raise failure
            return mock.Mock(stdout={"rev-parse": branch, "remote": "https://h.example/a/b.git"}
                             .get(command[1], ""))
        for branch, failure, text in (
                ("claude/t04-x-g1", OSError(), "cannot be confirmed"),
                ("claude/t04-x-g1", subprocess.TimeoutExpired("gh", 60), "cannot be confirmed"),
                ("next", OSError(), "names no task")):
            out = io.StringIO()
            with self.subTest(branch=branch), redirect_stdout(out), \
                    mock.patch.object(check_repo.subprocess, "run", answers):
                self.assertEqual(check_repo.check_lease(ROOT), 1)
            self.assertIn(text, out.getvalue())

    def test_the_hook_stops_a_commit_and_replaces_no_other(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            def git(*args: str) -> int:
                return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@h.example",
                                       *args], cwd=root, capture_output=True, timeout=60).returncode
            git("init", "-q")
            self.assertEqual(check_repo.install_hook(root), 0)
            self.assertEqual(check_repo.install_hook(root), 0)  # again: nothing to do
            (root / "tools").mkdir()
            for code in (1, 0):  # the check decides
                (root / "tools" / "check_repo.py").write_text(f"raise SystemExit({code})")
                self.assertEqual(git("commit", "-q", "--allow-empty", "-m", "x") != 0, bool(code))
            hook = root / ".git" / "hooks" / "pre-commit"
            hook.write_text("other", encoding="utf-8")
            self.assertEqual(check_repo.install_hook(root), 1)
            self.assertEqual(hook.read_text(encoding="utf-8"), "other")


class PendingChecksTest(unittest.TestCase):
    """D-089: the freeze and the register, on a tiny made repository of opaque source files."""
    ORIGINAL = ("class T:\n    def test_a(self):\n        pass\n\n"
                "    def test_b(self):\n        pass\n")

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / check_repo.PENDING
        self.name = check_repo.ORIGINAL + "test_x.py"
        self.put("src/a.py", "a = 1\n")
        self.put(f"{check_repo.PENDING}/{self.name}", self.ORIGINAL)
        self.put("tests/unit/test_x.py", "class T:\n    def test_a(self):\n        pass\n")
        self.register()
        self.freeze()

    def put(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")

    def register(self, replaced: str = "T.test_a", open_: str = "T.test_b",
                 products: str = "src/a.py") -> None:
        self.put(f"{check_repo.PENDING}/CHECKS.md",
                 f"## {self.name}\n產品檔：{products}\n### {check_repo.REPLACED}\n- {replaced}\n"
                 f"### 未驗\n- {open_}\n")

    def freeze(self, reason: str = "reason", names: tuple[str, ...] = ()) -> None:
        names = names or ("src/a.py", f"{check_repo.PENDING}/{self.name}")
        rows = "".join(f"| {n} | {hashlib.sha256((self.root / n).read_bytes()).hexdigest()} "
                       f"| {reason} |\n" for n in names)
        self.put(f"{check_repo.PENDING}/FREEZE.md",
                 "| 檔案 | SHA-256 | 理由 |\n|---|---|---|\n" + rows)

    def told(self) -> str:
        return "\n".join(check_repo.check_pending(self.root))

    def test_a_complete_register_passes(self) -> None:
        self.assertEqual(self.told(), "")
        self.assertIn("2 項，1 項", check_repo.pending_summary(self.root))
        self.assertIn("不表示這些防護已驗證", check_repo.pending_summary(self.root))

    def test_a_changed_or_missing_frozen_file_is_unverified(self) -> None:
        for name in ("src/a.py", f"{check_repo.PENDING}/{self.name}"):
            path = self.root / name
            kept = path.read_bytes()
            path.write_bytes(kept + b"# changed\n")
            self.assertIn(f"{name}: frozen file changed; its protection is unverified", self.told())
            path.unlink()
            self.assertIn(f"{name}: frozen file is missing", self.told())
            path.write_bytes(kept)

    def test_the_table_needs_a_reason_and_every_named_file(self) -> None:
        for reason in ("", "—"):
            self.freeze(reason)
            self.assertIn("needs file, SHA-256 and reason", self.told())
        self.freeze(names=("src/a.py",))
        self.assertIn("not listed in FREEZE.md", self.told())
        self.freeze()
        self.register(products="src/a.py, src/b.py")
        self.assertIn("src/b.py: named in the register but not in FREEZE.md", self.told())
        (self.folder / "FREEZE.md").unlink()
        self.assertIn("FREEZE.md: missing", self.told())

    def test_every_preserved_check_is_listed_once_and_claims_are_checked(self) -> None:
        self.register(open_="T.test_a")
        self.assertIn("listed exactly once", self.told())
        self.register(replaced="T.test_b", open_="T.test_a")  # test_b is not in tests/unit
        self.assertIn("T.test_b is called replaced", self.told())
        self.register(replaced="T.test_b → `test_x.py::T.test_a`", open_="T.test_a")
        self.assertEqual(self.told(), "")
        self.register(replaced="T.test_b → `test_x.py::T.test_gone`", open_="T.test_a")
        self.assertIn("is called replaced", self.told())

    def test_nothing_may_run_or_use_the_originals(self) -> None:
        self.put(f"{check_repo.PENDING}/test_y.py", "")
        self.assertIn("only frozen_*.py and .md belong here", self.told())
        (self.folder / "test_y.py").unlink()
        module = check_repo.ORIGINAL + "test_x"
        for text in (f"import {module}\n", f"from {module} import T\n",
                     f"    import {check_repo.ORIGINAL}helper\n",
                     f"PATH = 'tests/{check_repo.PENDING.rpartition('/')[2]}'\n"):
            with self.subTest(text=text):
                self.put("tests/unit/test_z.py", text)
                self.assertIn("test_z.py: refers to the pending originals", self.told())

    def test_this_repository_is_consistent_and_the_runner_finds_no_original(self) -> None:
        self.assertEqual(check_repo.check_pending(ROOT), [])
        self.assertEqual(list((ROOT / check_repo.PENDING).rglob("test*.py")), [])


class CiWorkflowTest(unittest.TestCase):
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    def test_checkout_keeps_full_history_of_the_reviewed_head(self) -> None:
        # A shallow checkout would hide older commit messages from scan_messages.
        step = re.search(r"- uses: actions/checkout@.*?(?=\n {6}- |\Z)", self.text, re.DOTALL)
        self.assertIsNotNone(step)
        for line in ("fetch-depth: 0", "persist-credentials: false",
                     "ref: ${{ github.event.pull_request.head.sha || github.sha }}"):
            with self.subTest(line=line):
                self.assertRegex(step.group(0), r"(?m)^ +" + re.escape(line) + "$")

    def test_install_verifies_hashes(self) -> None:
        installs = re.findall(r"(?m)^.*\bpip install\b.*$", self.text)
        self.assertTrue(installs)
        for line in installs:
            with self.subTest(line=line):
                self.assertIn("--require-hashes -r requirements.txt", line)

    def test_actions_are_pinned_to_full_commit_sha(self) -> None:
        uses = re.findall(r"uses:\s*(\S+)", self.text)
        self.assertTrue(uses)
        for action in uses:
            with self.subTest(action=action):
                self.assertRegex(action, r"@[0-9a-f]{40}$")


class LockTest(unittest.TestCase):
    # One entry per requirement: backslash continuations (the hash lines) are joined first.
    entries = [
        line for line in (ROOT / "requirements.txt").read_text(encoding="utf-8")
        .replace("\\\n", " ").splitlines()
        if line and not line.startswith("#")
    ]
    lines = [entry.split(" --hash=")[0].rstrip() for entry in entries]

    def test_every_requirement_is_an_exact_pin(self) -> None:
        for line in self.lines:
            with self.subTest(line=line):
                self.assertRegex(line, r"^[A-Za-z0-9._-]+==[0-9][0-9A-Za-z.+]*( ; .+)?$")

    def test_every_requirement_has_only_sha256_hashes(self) -> None:
        self.assertTrue(self.entries)
        for entry, line in zip(self.entries, self.lines):
            with self.subTest(line=line):
                self.assertRegex(entry[len(line):], r"^( +--hash=sha256:[0-9a-f]{64})+ *$")

    def test_lock_covers_installed_dependency_closure(self) -> None:
        try:
            from packaging.requirements import Requirement
            from packaging.utils import canonicalize_name
        except ImportError:
            self.skipTest("requirements.txt is not installed")
        pins = {canonicalize_name(r.name): r for r in map(Requirement, self.lines)}
        todo = [(name, frozenset()) for name in
                ("cryptography", "numpy", "pandas", "streamlit")]
        seen = set()
        while todo:
            name, extras = todo.pop()
            if (name, extras) in seen:
                continue
            seen.add((name, extras))
            self.assertIn(name, pins)
            try:
                dist = metadata.distribution(name)
            except metadata.PackageNotFoundError:
                self.skipTest(f"{name} is not installed")
            self.assertTrue(pins[name].specifier.contains(dist.version), f"{name} {dist.version}")
            for req in map(Requirement, dist.requires or []):
                if req.marker is None or any(req.marker.evaluate({"extra": e}) for e in {"", *extras}):
                    todo.append((canonicalize_name(req.name), frozenset(req.extras)))


if __name__ == "__main__":
    unittest.main()

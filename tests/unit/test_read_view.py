"""T-253, T-285: `status`, `due` and next_read read each file once (D-089, D-090).

No draw row, run record or server answer is made up: the tables are the header alone
(draws.CANONICAL), the update log is the line the product writes when it cannot take the
lock, an unreadable file is a folder, and other bytes are files of this repository.
"""
from __future__ import annotations

import collections
import contextlib
import io
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts"):
    sys.path.insert(0, str(ROOT / extra))

import data_cli  # noqa: E402

from lotto_studio.data import daily, draws, due, lock, readview, routine  # noqa: E402

HEADER_ONLY = (",".join(draws.CANONICAL) + "\n").encode()
OPENED: list[str] = []
LISTENING = False


def hook(event: str, args: tuple) -> None:
    if LISTENING and event == "open" and isinstance(args[0], str):
        OPENED.append(args[0])


sys.addaudithook(hook)


class ReadViewTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)

    def cli(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = data_cli.main(["--data-dir", str(self.data), *argv])
        return code, out.getvalue(), err.getvalue()

    def counted(self, command: str) -> tuple[tuple[int, str, str], collections.Counter]:
        global LISTENING
        OPENED.clear()
        LISTENING = True
        try:
            said = self.cli(command)
        finally:
            LISTENING = False
        inside = f"{self.data.resolve()}{os.sep}"
        return said, collections.Counter(p[len(inside):] for p in OPENED if p.startswith(inside))

    def test_one_read_per_file_and_the_same_output(self) -> None:
        for folder in ("canonical", "observations", "daily"):
            (self.data / folder).mkdir()
            for game in draws.GAMES:
                (self.data / folder / f"draws_{game}.csv").write_bytes(HEADER_ONLY)
        with lock.data_lock(self.data):
            self.cli("--lock-timeout", "0", "update")
        for unreadable in (None, daily.LOG_FILE):
            if unreadable:
                (self.data / unreadable).mkdir()
            for command in ("status", "due"):
                with self.subTest(command=command, unreadable=unreadable):
                    said, opened = self.counted(command)
                    self.assertTrue(opened)
                    self.assertEqual({p: n for p, n in opened.items() if n > 1}, {})
                    with mock.patch.object(data_cli, "_one_view", lambda args: args):
                        self.assertEqual(self.cli(command), said)

    def test_next_read_opens_the_log_once(self) -> None:
        """T-285: also for halted(), which next_read asks; daily.run calls it in the lock.
        Real: an empty directory, so no log line is made up."""
        global LISTENING
        days = {next(iter(daily.NAMES)): datetime.now(due.TAIPEI).date()}
        OPENED.clear()
        LISTENING = True
        try:
            daily.next_read(self.data, days, routine.DRAW_TIME, routine.DELAY_HOURS)
        finally:
            LISTENING = False
        self.assertEqual(OPENED.count(str(self.data / daily.LOG_FILE)), 1)

    def test_every_caller_sees_the_first_answer(self) -> None:
        first, later = ((ROOT / name).read_bytes() for name in ("AGENTS.md", "requirements.txt"))
        path = self.data / "file"
        view = readview.ReadView(self.data) / "file"
        absent = readview.ReadView(self.data) / "absent"
        path.write_bytes(first)
        self.assertFalse(absent.is_file())
        self.assertTrue(view.is_file())
        path.write_bytes(later)
        (self.data / "absent").write_bytes(later)
        self.assertEqual(view.read_bytes(), first)
        self.assertEqual(view.read_text("utf-8"), (ROOT / "AGENTS.md").read_text("utf-8"))
        with self.assertRaises(FileNotFoundError):
            absent.read_text("utf-8")

    def test_an_unreadable_file_is_an_error_for_every_caller(self) -> None:
        (self.data / "folder").mkdir()
        view = readview.ReadView(self.data) / "folder"
        self.assertEqual((view.exists(), view.is_file()), (True, False))
        for _ in range(2):
            with self.assertRaises(OSError):
                view.read_text("utf-8")
            with self.assertRaises(OSError), view.open("rb") as handle:
                handle.read(1)

    def test_a_view_can_only_read(self) -> None:
        view = readview.ReadView(self.data)
        for name in ("write_bytes", "write_text", "unlink", "mkdir", "rename", "replace"):
            self.assertFalse(hasattr(view, name), name)
        with self.assertRaises(ValueError), view.open("ab"):
            pass
        self.assertFalse(data_cli.WRITERS & {"status", "due"})


if __name__ == "__main__":
    unittest.main()

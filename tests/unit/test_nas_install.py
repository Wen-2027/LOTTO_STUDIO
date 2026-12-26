"""NAS installer: static checks and the guard hours over every minute of a day (D-089).

No fake NAS, Docker answer, DSM output, account list or planted file is made up.
"""
from __future__ import annotations

import ast
import contextlib
import io
import re
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy" / "nas"))

import install  # noqa: E402
import nas_run  # noqa: E402

TAIPEI = timezone(timedelta(hours=8))


def every_minute() -> list[datetime]:
    """All 1440 minutes of the current Taipei day."""
    start = datetime.now(TAIPEI).replace(hour=0, minute=0, second=0, microsecond=0)
    return [start + timedelta(minutes=n) for n in range(24 * 60)]


class GuardTest(unittest.TestCase):
    def test_window_in_taipei_time(self) -> None:
        def refused(now: datetime, lead: int) -> bool:
            try:
                install.guard_time(lead, now.astimezone(timezone.utc))
            except install.Stop:
                return True
            return False

        for lead in (0, 30):
            with self.subTest(lead=lead):
                found = {n for n, now in enumerate(every_minute()) if refused(now, lead)}
                self.assertEqual(found, set(range(19 * 60 + 45 - lead, 20 * 60 + 15)))

    def test_hours_the_one_key_run_keeps_off(self) -> None:
        found = {n for n, now in enumerate(every_minute()) if nas_run.hands_off(now)}
        self.assertEqual(found, set(range(19 * 60 + 15, 20 * 60 + 15))
                         | set(range(15, 4 * 60 + 30)))


class CommandTest(unittest.TestCase):
    def test_files_in_the_folder_do_not_stand_in_for_modules(self) -> None:
        """Static only: the installer does not add its folder to the module path itself."""
        self.assertNotIn("sys.path.insert", Path(install.__file__).read_text("utf-8"))

    def test_unknown_command(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(install.main([]), 2)

    def test_syntax_of_dsm_python(self) -> None:
        for name in ("install.py", "nas_run.py"):
            text = (ROOT / "deploy" / "nas" / name).read_text("utf-8")
            ast.parse(text, feature_version=(3, 8))


class AutoTest(unittest.TestCase):
    def test_the_command_of_the_task(self) -> None:
        """The task's command is the documented one; DSM output is not imitated."""
        documented = re.search(r"代表這個前綴：\n\n```bash\nsudo (.+)\n",
                               (ROOT / "deploy/nas/README.md").read_text("utf-8"))[1]
        self.assertEqual(install.WATCH, f"{documented} status")


if __name__ == "__main__":
    unittest.main()

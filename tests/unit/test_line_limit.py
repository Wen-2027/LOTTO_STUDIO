"""CHECKPOINT's line limit counts hand-written lines only."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import check_repo  # noqa: E402
import status  # noqa: E402


TEXT = (ROOT / "CHECKPOINT.md").read_text("utf-8")


class GeneratedBlockTest(unittest.TestCase):
    def test_only_the_block_of_the_writer_is_left_out(self) -> None:
        head, rest = TEXT.split(status.START)
        self.assertEqual(check_repo.GENERATED.sub("", TEXT), head + rest.split(status.END)[1])

    def test_without_its_closing_line_everything_counts(self) -> None:
        broken = TEXT.replace(status.END, "")
        self.assertEqual(check_repo.GENERATED.sub("", broken), broken)


if __name__ == "__main__":
    unittest.main()

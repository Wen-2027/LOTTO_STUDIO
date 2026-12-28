"""CHECKPOINT's line limit counts hand-written lines only."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import check_repo  # noqa: E402
import status  # noqa: E402


TEXT = (ROOT / "CHECKPOINT.md").read_text("utf-8")
LONG = (ROOT / "SPEC.md").read_text("utf-8")  # real lines, more than CHECKPOINT's limit


def too_long(text: str) -> bool:
    """Whether a copy of CHECKPOINT holding `text` exceeds its line limit."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "CHECKPOINT.md"
        path.write_text(text, "utf-8")
        return any("exceeds limit" in e for e in check_repo.check_file(Path(tmp), path))


class GeneratedBlockTest(unittest.TestCase):
    def test_only_the_block_of_the_writer_is_left_out(self) -> None:
        head, rest = TEXT.split(status.START)
        self.assertEqual(check_repo.GENERATED.sub("", TEXT), head + rest.split(status.END)[1])

    def test_without_its_closing_line_everything_counts(self) -> None:
        broken = TEXT.replace(status.END, "")
        self.assertEqual(check_repo.GENERATED.sub("", broken), broken)

    def test_lines_inside_the_one_block_are_not_counted(self) -> None:
        self.assertGreater(len(LONG.splitlines()), check_repo.LINE_LIMITS["CHECKPOINT.md"])
        self.assertFalse(too_long(TEXT))
        self.assertFalse(too_long(TEXT.replace(status.END, LONG + status.END)))

    def test_a_second_pair_hides_nothing(self) -> None:
        self.assertTrue(too_long(f"{TEXT}{status.START}\n{LONG}{status.END}\n"))

    def test_an_extra_marker_line_leaves_everything_counted(self) -> None:
        head, rest = TEXT.split(status.START)
        for name, text in (
            ("start", f"{head}{status.START}\n{LONG}{status.START}{rest}"),
            ("end", TEXT.replace(status.END, f"{LONG}{status.END}\n{status.END}")),
        ):
            with self.subTest(name):
                self.assertTrue(too_long(text))


if __name__ == "__main__":
    unittest.main()

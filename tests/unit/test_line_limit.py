"""CHECKPOINT's line limit counts hand-written lines only."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import check_repo  # noqa: E402
import status  # noqa: E402


class GeneratedBlockTest(unittest.TestCase):
    def test_markers_match_the_writer(self) -> None:
        block = f"{status.START}\nrow\nrow\n{status.END}"
        self.assertEqual(check_repo.GENERATED.sub("", f"a\n{block}\nb"), "a\n\nb")

    def test_text_outside_the_block_is_kept(self) -> None:
        for text in ("a\nb", f"{status.START}\nunclosed", f"see {status.START} inline {status.END}"):
            self.assertEqual(check_repo.GENERATED.sub("", text), text)


if __name__ == "__main__":
    unittest.main()

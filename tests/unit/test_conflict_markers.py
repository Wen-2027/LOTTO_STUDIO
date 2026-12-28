"""Leftover merge conflict markers fail the gate; the markers here are the ones git itself writes."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import check_repo  # noqa: E402


def merged(*options: str) -> list[str]:
    """git's merge of three real files of this repository, which cannot agree."""
    names = ("README.md", "AGENTS.md", "BLUEPRINT.md")  # ours, base, theirs
    done = subprocess.run(["git", "merge-file", "-p", *options, *names],
                          cwd=ROOT, capture_output=True, encoding="utf-8", timeout=60)
    assert done.returncode > 0, done.stderr  # the number of conflicts
    return done.stdout.splitlines(keepends=True)


def found(text: str) -> list[str]:
    """The conflict errors for a copy holding `text`."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "README.md"
        path.write_text(text, "utf-8")
        return [e for e in check_repo.check_file(Path(tmp), path) if "conflict" in e]


class ConflictMarkerTest(unittest.TestCase):
    def test_a_conflict_written_by_git_fails_and_names_the_line(self) -> None:
        lines = merged()
        first = next(n for n, line in enumerate(lines, 1) if line.startswith("<" * 7 + " "))
        self.assertIn("=" * 7 + "\n", lines)
        self.assertEqual(found("".join(lines)), [f"README.md: merge conflict marker at line {first}"])

    def test_any_one_labelled_marker_left_behind_fails(self) -> None:
        lines = merged("--diff3")
        for sign in "<|>":
            with self.subTest(sign=sign):
                left = next(line for line in lines if line.startswith(sign * 7 + " "))
                text = (ROOT / "README.md").read_text("utf-8") + left
                self.assertEqual(len(found(text)), 1)

    def test_a_setext_heading_underline_passes(self) -> None:
        text = (ROOT / "README.md").read_text("utf-8")
        title = text.splitlines()[0]
        self.assertTrue(title.startswith("# "))
        underline = next(line for line in merged() if line == "=" * 7 + "\n")
        self.assertEqual(found(text.replace(title + "\n", title[2:] + "\n" + underline, 1)), [])

    def test_no_tracked_file_of_this_repository_is_reported(self) -> None:
        errors = [e for path in check_repo.tracked_files(ROOT)
                  for e in check_repo.check_file(ROOT, path) if "conflict" in e]
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()

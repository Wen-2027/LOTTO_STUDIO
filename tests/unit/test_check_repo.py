"""Negative tests for the repository gate. All inputs are abstract test values."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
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

    def test_links(self) -> None:
        for bad in (b"[a](missing.md)", b'[a](missing.md "t")', b"[a](<missing.md>)", b"[a](../x.md)"):
            with self.subTest(bad=bad):
                self.assertTrue(self.check("l.md", bad))
        self.assertEqual(self.check("ok.md", b"```\n[a](missing.md)\n```\n[b](#c)\n"), [])

    def test_limits_and_encoding(self) -> None:
        self.assertTrue(self.check("CHECKPOINT.md", b"x\n" * 61))
        self.assertTrue(self.check("big.md", b"x" * 200_001))
        self.assertTrue(self.check("bin.md", b"\xff\xfe"))
        self.assertEqual(self.check("empty.md", b""), [])


if __name__ == "__main__":
    unittest.main()

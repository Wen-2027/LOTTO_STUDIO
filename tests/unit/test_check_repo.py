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
        self.assertTrue(self.check("CHECKPOINT.md", b"x\n" * 61))
        self.assertTrue(self.check("big.md", b"x" * 200_001))
        self.assertTrue(self.check("bin.md", b"\xff\xfe"))
        self.assertEqual(self.check("empty.md", b""), [])


if __name__ == "__main__":
    unittest.main()

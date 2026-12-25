"""The access check before the first transfer (D-068), against a FAKE GitHub.

How the real service answers is not verified here. Repository, tokens and key are made up.
"""
from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy" / "nas"))

import owner_pc  # noqa: E402

REPO = "made-up-owner/made-up-data"
READ, WRITE = "github_pat_" + "r" * 30, "github_pat_" + "w" * 30  # test values only
KEY = base64.b64encode(bytes(range(32))).decode()
ALL = 15


class CheckStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo: dict[str, object] = {"full_name": REPO, "private": True,
                                        "has_pages": False, "default_branch": "main"}
        self.people, self.branch, self.bundle = 1, 200, b"ciphertext"
        self.sees = {READ: [REPO], WRITE: [REPO]}
        self.writes = {(WRITE, REPO)}
        self.days: dict[str, int | None] = {READ: None, WRITE: None}  # None: no end
        self.extra: dict[str, list[str]] = {READ: [], WRITE: []}  # lists it may also read
        self.files: object = [{"name": "README.md"}, {"name": "draws.lsbundle"}]
        self.answers: dict[str, int] = {}  # path -> status that replaces the answer
        self.requests: list[tuple[str, str, dict[str, str], bytes]] = []
        case = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: object) -> None:
                pass

            def do_GET(self) -> None:
                self.serve("GET")

            def do_POST(self) -> None:
                self.serve("POST")

            def serve(self, method: str) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                headers = {k.lower(): v for k, v in self.headers.items()}
                case.requests.append((method, self.path, headers, body))
                token = headers["authorization"].removeprefix("Bearer ")
                status, data = case.answer(method, self.path.split("?")[0], token)
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", "/elsewhere")
                days = case.days.get(token)
                if days is not None:
                    end = datetime.now(timezone.utc) + timedelta(days=days)
                    self.send_header("github-authentication-token-expiration",
                                     f"{end:%Y-%m-%d %H:%M:%S} UTC")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for patch in (mock.patch.object(owner_pc, "GITHUB",
                                        f"http://127.0.0.1:{server.server_address[1]}"),
                      mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1",
                                                   "NO_PROXY": "127.0.0.1"})):
            patch.start()
            self.addCleanup(patch.stop)

    def answer(self, method: str, path: str, token: str) -> tuple[int, bytes]:
        if path in self.answers:
            return self.answers[path], b"{}"
        if method == "POST":
            repo = path.removeprefix("/repos/").removesuffix("/git/blobs")
            return (201 if (token, repo) in self.writes else 403), b"{}"
        answers = {f"/repos/{REPO}": self.repo,
                   f"/repos/{REPO}/collaborators": [{}] * self.people,
                   "/user/repos": [{"full_name": name} for name in self.sees[token]]}
        if path.removeprefix(f"/repos/{REPO}/") in ("keys", "hooks", "actions/secrets"):
            return (200 if path.removeprefix(f"/repos/{REPO}/") in self.extra[token]
                    else 403), b"[]"
        if path in answers:
            return 200, json.dumps(answers[path]).encode()
        if path == f"/repos/{REPO}/branches/main":
            return self.branch, b"{}"
        if path == f"/repos/{REPO}/contents/draws.lsbundle":
            return 200, self.bundle
        if path == f"/repos/{REPO}/contents/":
            return 200, json.dumps(self.files).encode()
        return 404, b"{}"

    def check(self, *extra: str, write: str = WRITE, read: str = READ, key: str = KEY,
              repo: str = REPO) -> tuple[int, list[str]]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), \
                mock.patch.object(owner_pc.getpass, "getpass", side_effect=[write, read, key]):
            code = owner_pc.main(["check-store", "--repo", repo, *extra])
        text = out.getvalue()
        for secret in (WRITE, READ, KEY, *REPO.split("/"), "127.0.0.1", "github.com"):
            self.assertNotIn(secret, text)
        return code, text.splitlines()

    def bad(self, **changes: object) -> list[str]:
        """The checks that did not pass, after a change of the fake service."""
        old = {name: getattr(self, name) for name in changes}
        for name, value in changes.items():
            setattr(self, name, value)
        code, lines = self.check()
        for name, value in old.items():
            setattr(self, name, value)
        found = [line for line in lines if "｜" in line and not line.startswith(("通過", "期限"))]
        self.assertEqual(code, 1 if found else 0)
        return found

    def test_all_good(self) -> None:
        code, lines = self.check()
        self.assertEqual(code, 0, lines)
        self.assertIn(f"{ALL}/{ALL} 項通過；沒有傳送任何開獎資料。", lines)
        for method, path, headers, body in self.requests:
            self.assertEqual(headers["user-agent"], "bundle-client/1")
            self.assertNotIn(KEY, path + str(headers) + body.decode())
            if method == "POST":  # nothing but the fixed text is ever sent
                self.assertEqual(json.loads(body),
                                 {"content": "permission test", "encoding": "utf-8"})
                self.assertTrue(path.endswith("/git/blobs"))
            else:
                self.assertEqual(body, b"")

    def test_each_fault_is_named(self) -> None:
        code_repo = owner_pc.CODE_REPO
        for changes, expected in (
                ({"repo": self.repo | {"private": False}}, ["未通過｜該庫為私人"]),
                ({"repo": self.repo | {"private": "true"}}, ["未通過｜該庫為私人"]),
                ({"repo": self.repo | {"has_pages": True}}, ["未通過｜沒有發布成網站"]),
                ({"repo": self.repo | {"default_branch": "x"}}, ["未通過｜預設分支為 main 且已有內容"]),
                ({"branch": 404}, ["未通過｜預設分支為 main 且已有內容"]),
                ({"people": 2}, ["未通過｜協作者只有本人"]),
                ({"writes": {(WRITE, REPO), (READ, REPO)}}, ["未通過｜讀取權杖不能寫入"]),
                ({"writes": set()}, ["未通過｜寫入權杖可以寫入"]),
                ({"writes": {(WRITE, REPO), (WRITE, code_repo)}}, ["未通過｜寫入權杖不能寫公開程式庫"]),
                ({"sees": {READ: [REPO, "x/other"], WRITE: [REPO]}},
                 ["未通過｜讀取權杖只看得到這一個私人庫"]),
                ({"sees": {READ: [REPO], WRITE: [REPO, "x/other"]}},
                 ["未通過｜寫入權杖只看得到這一個私人庫"]),
                ({"extra": {READ: [], WRITE: ["keys"]}}, ["未通過｜寫入權杖沒有查到管理類權限"]),
                ({"extra": {READ: [], WRITE: ["hooks"]}}, ["未通過｜寫入權杖沒有查到管理類權限"]),
                ({"extra": {READ: ["actions/secrets"], WRITE: []}},
                 ["未通過｜讀取權杖沒有查到管理類權限"])):
            with self.subTest(changes=changes):
                self.assertEqual(self.bad(**changes), expected)

    def test_the_life_of_a_token_is_told_but_never_counted_as_a_pass(self) -> None:
        def told() -> list[str]:
            code, lines = self.check()
            self.assertEqual(code, 0, lines)
            self.assertIn(f"{ALL}/{ALL} 項通過；沒有傳送任何開獎資料。", lines)
            return [line for line in lines if "到期" in line or line.startswith("期限")]

        forever = "GitHub 沒有回報到期日，視為永久（D-076）"
        self.assertEqual(told(), [f"期限（不計入通過項數）｜{name}：{forever}"
                                  for name in ("讀取權杖", "寫入權杖")])
        self.days = {READ: 30, WRITE: None}
        end = datetime.now(timezone.utc) + timedelta(days=30)
        lines = told()
        self.assertIn(f"讀取權杖：{end:%Y-%m-%d} 到期，不是永久", lines[0])
        self.assertIn(forever, lines[1])
        odd = owner_pc.Message()
        odd["github-authentication-token-expiration"] = "someday"
        for answer, expected in (((200, odd, b""), "有到期日但無法辨識"),
                                 ((0, owner_pc.Message(), b""), "讀不到"),
                                 ((401, owner_pc.Message(), b""), "讀不到")):
            with self.subTest(expected), \
                    mock.patch.object(owner_pc, "github", return_value=answer):
                self.assertIn(expected, owner_pc.lifetime(READ, REPO))

    def test_what_cannot_be_read_does_not_pass(self) -> None:
        for path, expected in (
                (f"/repos/{REPO}/collaborators", ["需人工確認｜協作者只有本人"]),
                ("/user/repos", ["需人工確認｜讀取權杖只看得到這一個私人庫",
                                 "需人工確認｜寫入權杖只看得到這一個私人庫"]),
                (f"/repos/{REPO}/keys", ["需人工確認｜讀取權杖沒有查到管理類權限",
                                         "需人工確認｜寫入權杖沒有查到管理類權限"]),
                (f"/repos/{REPO}/git/blobs", ["需人工確認｜讀取權杖不能寫入",
                                              "需人工確認｜寫入權杖可以寫入"]),
                (f"/repos/{owner_pc.CODE_REPO}/git/blobs", ["需人工確認｜寫入權杖不能寫公開程式庫"])):
            for status in (500, 302):
                with self.subTest(path=path, status=status):
                    self.assertEqual(self.bad(answers={path: status}), expected)
        self.assertNotIn("/elsewhere", [path for _, path, _, _ in self.requests])
        with mock.patch.object(owner_pc, "GITHUB", "http://127.0.0.1:1"):
            self.assertEqual(self.check()[0], 1)

    def test_what_the_owner_types(self) -> None:
        self.assertIn("未通過｜兩把權杖不同", self.check(read=WRITE)[1])
        for key in ("", "A" * 44, base64.b64encode(b"short").decode(), "不是金鑰"):
            self.assertIn("未通過｜金鑰為 32 位元組", self.check(key=key)[1])
        before = len(self.requests)
        self.assertEqual(self.check(write="a b")[0], 1)
        self.assertEqual(self.check(read="權杖")[0], 1)
        self.assertEqual(self.check(repo="owner/..")[0], 1)
        self.assertEqual(len(self.requests), before)
        self.assertEqual(self.check(repo=owner_pc.CODE_REPO)[0], 1)

    def test_fetching_the_bundle_with_the_read_token(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "draws.lsbundle"
            self.people = 2
            self.assertEqual(self.check("--save", str(target))[0], 1)
            self.assertFalse(target.exists())  # not while anything is wrong
            self.people = 1
            self.assertEqual(self.check("--save", str(target))[0], 0)
            self.assertEqual(target.read_bytes(), b"ciphertext")
            self.assertEqual(self.requests[-1][2]["authorization"], f"Bearer {READ}")
            for number, files in enumerate((  # anything else there is for the Owner to see
                    [*self.files, {"name": "x.zip"}], [{"name": "README.md"}], [], {})):
                with self.subTest(files=files), mock.patch.object(self, "files", files):
                    self.assertEqual(self.check("--save", f"{target}-{number}")[0], 1)
            self.bundle = b"other"
            self.assertEqual(self.check("--save", str(target))[0], 1)
            self.assertEqual(target.read_bytes(), b"ciphertext")
            self.bundle = b""
            self.assertEqual(self.check("--save", str(target) + "2")[0], 1)

    def test_needs_no_installed_packages(self) -> None:
        text = (ROOT / "deploy" / "nas" / "owner_pc.py").read_text("utf-8")
        for name in ("cryptography", "pandas", "githubstore", "bundle import"):
            self.assertNotIn(f"import {name}", text)
            self.assertNotIn(f"from {name}", text)


if __name__ == "__main__":
    unittest.main()

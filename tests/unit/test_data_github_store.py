"""The bundle in a private GitHub repository (T-81, D-063), against a FAKE server.

Every request goes to a server of this test on 127.0.0.1; the fixed host is patched
and nothing outside is contacted. Every row is MADE UP (test_ui_local_data), as are
the repository, the tokens, the key and the owner; the transfer allow list is
patched here only.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import logging
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import test_ui_local_data as fixtures
from test_ui_attribution import DIRECT, rows
from test_ui_owner_gate import USER
from test_ui_remote_data import FLOOR, KEY_TEXT, SHA, RemoteBase

sys.path.append(str(fixtures.ROOT / "scripts"))
sys.path.append(str(fixtures.ROOT / "deploy" / "nas"))

import data_cli  # noqa: E402
import nas_run  # noqa: E402
from lotto_studio.data import (blobstore, bundle, githubstore, publish,  # noqa: E402
                               reader)
from lotto_studio.ui import local_data, owner_gate  # noqa: E402

REPO = "made-up-owner/made-up-data"
READ, WRITE = "read-" + "r" * 30, "write-" + "w" * 30  # test values only
KEY = base64.b64decode(KEY_TEXT)
FILE = f"/repos/{REPO}/contents/{blobstore.BUNDLE_NAME}"
ALLOWED = mock.patch.object(publish, "CLOUD_TRANSFER_ALLOWED", frozenset({DIRECT}))


class FakeGitHub:
    """The three calls the stores make. `answers` are served first, in order."""

    def __init__(self, case: unittest.TestCase) -> None:
        self.file: bytes | None = None
        self.private = True
        self.full_name = REPO
        self.requests: list[tuple[str, str, dict[str, str]]] = []
        self.answers: list[tuple[int, dict[str, str], bytes]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: object) -> None:
                pass

            def do_GET(self) -> None:
                self.handle_one("GET")

            def do_PUT(self) -> None:
                self.handle_one("PUT")

            def handle_one(self, method: str) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                headers = {k.lower(): v for k, v in self.headers.items()}
                fake.requests.append((method, self.path, headers))
                status, extra, data = (fake.answers.pop(0) if fake.answers
                                       else fake.answer(method, self.path, headers, body))
                self.send_response(status)
                for name, value in {"Content-Length": str(len(data)), **extra}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(data)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        case.addCleanup(server.server_close)
        case.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_address[1]}"

    def sha(self) -> str:
        return hashlib.sha1(self.file or b"").hexdigest()

    def answer(self, method: str, path: str, headers: dict[str, str],
               body: bytes) -> tuple[int, dict[str, str], bytes]:
        token = headers.get("authorization", "").removeprefix("Bearer ")
        if token not in (READ, WRITE):
            return 401, {}, b"{}"
        if path == f"/repos/{REPO}":
            info = {"full_name": self.full_name, "private": self.private}
            return 200, {}, json.dumps(info).encode()
        if method == "GET" and path == f"{FILE}?ref=main":
            if self.file is None:
                return 404, {}, b"{}"
            etag = f'"{self.sha()}"'
            if headers.get("if-none-match") == etag:
                return 304, {"ETag": etag}, b""
            if headers["accept"] == githubstore.RAW:
                return 200, {"ETag": etag}, self.file
            return 200, {}, json.dumps({"sha": self.sha(), "content": ""}).encode()
        if method == "PUT" and path == FILE:
            if token != WRITE:
                return 403, {}, b"{}"
            change = json.loads(body)
            if self.file is not None and "sha" not in change:
                return 422, {}, b"{}"
            if change.get("sha", self.sha()) != self.sha():
                return 409, {}, b"{}"
            status = 201 if self.file is None else 200
            self.file = base64.b64decode(change["content"])
            return status, {}, b"{}"
        return 404, {}, b"{}"

    def calls(self) -> list[str]:
        return [f"{method} {path}" for method, path, _ in self.requests]


def isolate(case: unittest.TestCase) -> tuple[FakeGitHub, list[float], list[float]]:
    """A fake server as the fixed host, empty process state, a hand-set clock."""
    fake, now, slept = FakeGitHub(case), [1000.0], []
    for patch in (mock.patch.object(githubstore, "API", fake.url),
                  mock.patch.object(githubstore, "_clock", lambda: now[0]),
                  mock.patch.object(githubstore, "_sleep", slept.append),
                  mock.patch.dict(githubstore._CACHE, clear=True),
                  mock.patch.dict(githubstore._HOLD, clear=True),
                  mock.patch.object(reader.MemoryFloor, "newest", ""),
                  mock.patch.object(reader, "EARLIEST_MINIMUM", FLOOR),  # made-up old dates
                  mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1",
                                               "NO_PROXY": "127.0.0.1"})):
        patch.start()
        case.addCleanup(patch.stop)
    return fake, now, slept


def cleared(blob: bytes) -> publish.ClearedBundle:
    """Reaches for the private seal: only to test how a store writes."""
    return publish.ClearedBundle(blob, publish._SEAL)


class StoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.fake, self.now, self.slept = isolate(self)

    def reader(self, token: str = READ) -> githubstore.GitHubReader:
        return githubstore.GitHubReader(REPO, token)

    def test_host_is_fixed_and_settings_are_checked_before_any_request(self) -> None:
        source = Path(githubstore.__file__).read_text("utf-8")
        self.assertIn('API = "https://api.github.com"', source)
        self.assertNotIn("environ", source)
        for repo in ("", "name", "a/b/c", "owner/..", "owner/.", "o wner/x", "owner/x?y",
                     "https://example.invalid/x"):
            with self.subTest(repo=repo), self.assertRaises(githubstore.BadRepoName):
                githubstore.GitHubReader(repo, READ)
        for token in ("", " ", "a b", "a\r\nX-Header: 1", "權杖"):
            with self.subTest(token=token), self.assertRaises(githubstore.BadCredential):
                githubstore.GitHubReader(REPO, token)
        self.assertEqual(self.fake.requests, [])

    def test_the_reader_cannot_write(self) -> None:
        with self.assertRaises(publish.TransferDenied):
            self.reader().put(cleared(b"blob"))
        self.assertEqual(self.fake.requests, [])

    def test_read_request_cache_and_etag(self) -> None:
        store = self.reader()
        self.assertIsNone(store.get())  # 404: no bundle
        self.fake.file = b"one"
        self.assertEqual((store.get(), store.get()), (b"one", b"one"))
        self.assertEqual(len(self.fake.requests), 2)  # the second came from the cache
        _, path, headers = self.fake.requests[-1]
        self.assertEqual((path, headers["accept"], headers["authorization"],
                          headers["user-agent"]),
                         (f"{FILE}?ref=main", githubstore.RAW, f"Bearer {READ}",
                          githubstore.USER_AGENT))
        for word in ("lotto", "wen", REPO.split("/")[0]):
            self.assertNotIn(word, githubstore.USER_AGENT.lower())
        self.now[0] += githubstore.CACHE_SECONDS
        self.assertEqual(store.get(), b"one")  # asked again: 304
        self.assertEqual(self.fake.requests[-1][2]["if-none-match"], f'"{self.fake.sha()}"')
        self.fake.file = b"two"
        self.assertEqual(store.get(), b"one")  # still within the ten minutes
        self.now[0] += githubstore.CACHE_SECONDS
        self.assertEqual(store.get(), b"two")
        self.fake.file = None
        self.now[0] += githubstore.CACHE_SECONDS
        self.assertIsNone(store.get())
        self.assertEqual(githubstore._CACHE, {})

    def test_size_cap(self) -> None:
        self.fake.file = b"12345"
        with mock.patch.object(blobstore, "MAX_BUNDLE", 4), \
                self.assertRaisesRegex(bundle.BundleError, "too large"):
            self.reader().get()

    def test_bounded_retry_with_backoff_and_retry_after(self) -> None:
        self.fake.file = b"one"
        self.fake.answers = [(503, {}, b""), (500, {}, b"")]
        self.assertEqual(self.reader().get(), b"one")
        self.assertEqual((len(self.fake.requests), self.slept), (3, [1.0, 2.0]))
        githubstore._CACHE.clear()
        self.slept.clear()
        self.fake.answers = [(429, {"Retry-After": "7"}, b"")]
        self.assertEqual(self.reader().get(), b"one")
        self.assertEqual(self.slept, [7.0])
        githubstore._CACHE.clear()
        self.fake.requests.clear()
        self.fake.answers = [(502, {}, b"")] * 3
        with self.assertRaises(githubstore.StoreUnavailable):
            self.reader().get()
        with self.assertRaises(githubstore.StoreUnavailable):  # held, not asked again
            self.reader().get()
        self.assertEqual(len(self.fake.requests), githubstore.ATTEMPTS)
        self.now[0] += githubstore.HOLD_SECONDS
        self.assertEqual(self.reader().get(), b"one")

    def test_a_long_wait_or_a_refusal_is_not_retried(self) -> None:
        cases = (
            (429, {"Retry-After": "900"}, githubstore.StoreBusy, 900),
            (429, {}, githubstore.StoreBusy, 60),
            (503, {"Retry-After": "soon"}, githubstore.StoreUnavailable, 3600),
            (401, {}, githubstore.StoreRefused, 60),
            (403, {}, githubstore.StoreRefused, 60),
            (403, {"Retry-After": "120"}, githubstore.StoreBusy, 120),
            (403, {"X-RateLimit-Remaining": "0"}, githubstore.StoreBusy, 60),
            (451, {}, githubstore.StoreUnavailable, 60),
        )
        self.fake.file = b"one"
        for status, headers, error, hold in cases:
            with self.subTest(status=status, headers=headers):
                githubstore._HOLD.clear()
                githubstore._CACHE.clear()
                self.fake.requests.clear()
                self.fake.answers = [(status, headers, b"")]
                for wait in (0, hold - 1):  # honoured: nothing is asked in between
                    self.now[0] += wait
                    with self.assertRaises(error):
                        self.reader().get()
                self.assertEqual((len(self.fake.requests), self.slept), (1, []))
                self.now[0] += 1
                githubstore._CACHE.clear()
                self.assertEqual(self.reader().get(), b"one")

    def test_no_answer_and_half_an_answer(self) -> None:
        self.fake.file = b"complete"
        self.fake.answers = [(200, {"Content-Length": "99", "ETag": '"x"'}, b"half")]
        self.assertEqual(self.reader().get(), b"complete")  # not cached, asked again
        self.assertEqual(len(self.fake.requests), 2)
        githubstore._CACHE.clear()
        with mock.patch.object(githubstore, "API", "http://127.0.0.1:1"), \
                self.assertRaisesRegex(githubstore.StoreUnavailable, "^no answer"):
            self.reader().get()

    def test_a_redirect_is_never_followed(self) -> None:
        other = FakeGitHub(self)
        other.file = b"elsewhere"
        for status in (301, 302, 303, 307, 308):
            for store, act in ((self.reader(), lambda s: s.get()),
                               (githubstore.GitHubWriter(REPO, WRITE),
                                lambda s: s.put(cleared(b"blob")))):
                with self.subTest(status=status, store=type(store).__name__):
                    githubstore._HOLD.clear()
                    self.fake.answers = [(status, {"Location": f"{other.url}{FILE}"}, b"")]
                    with self.assertRaises(githubstore.StoreRedirected):
                        act(store)
        self.assertEqual(other.requests, [])

    def test_writer_creates_then_updates_one_file(self) -> None:
        store = githubstore.GitHubWriter(REPO, WRITE)
        store.put(cleared(b"one"))
        store.put(cleared(b"two"))
        self.assertEqual(self.fake.file, b"two")
        self.assertEqual(self.fake.calls(), [f"GET /repos/{REPO}", f"GET {FILE}?ref=main",
                                             f"PUT {FILE}"] * 2)
        with self.assertRaises(publish.TransferDenied):
            store.put(b"raw bytes")
        with self.assertRaises(githubstore.StoreError):
            store.get()

    def test_writer_refetches_once_on_a_conflict(self) -> None:
        store = githubstore.GitHubWriter(REPO, WRITE)
        self.fake.file = b"old"
        for status in (409, 422):
            for conflicts in (1, 2):
                with self.subTest(status=status, conflicts=conflicts):
                    self.fake.requests.clear()
                    real = self.fake.answer
                    left = [conflicts]

                    def answer(method: str, *rest: object) -> object:
                        if method == "PUT" and left[0]:
                            left[0] -= 1
                            return status, {}, b"{}"
                        return real(method, *rest)

                    with mock.patch.object(self.fake, "answer", answer):
                        if conflicts == 1:
                            store.put(cleared(f"new{status}".encode()))
                        else:
                            with self.assertRaises(githubstore.StoreUnavailable):
                                store.put(cleared(b"lost"))
                    self.assertEqual(self.fake.calls().count(f"PUT {FILE}"), 2)
        self.assertEqual(self.fake.file, b"new422")

    def test_writer_refuses_a_repository_that_is_not_private(self) -> None:
        for private, full_name in ((False, REPO), (None, REPO), ("true", REPO), (1, REPO),
                                   (True, "made-up-owner/another")):
            with self.subTest(private=private, full_name=full_name):
                self.fake.private, self.fake.full_name = private, full_name
                with self.assertRaises(githubstore.PublicRepository):
                    githubstore.GitHubWriter(REPO, WRITE).put(cleared(b"blob"))
        self.assertIsNone(self.fake.file)
        self.assertEqual(set(self.fake.calls()), {f"GET /repos/{REPO}"})

    def test_writer_refuses_the_public_code_repository(self) -> None:
        for name in ("Wen-2027/LOTTO_STUDIO", "wen-2027/lotto_studio"):
            with self.subTest(name=name), self.assertRaises(githubstore.PublicRepository):
                githubstore.GitHubWriter(name, WRITE)
        self.assertEqual(self.fake.requests, [])


class RepositoryBase(RemoteBase):
    """The app and the CLI set to the fake private repository."""

    def setUp(self) -> None:
        super().setUp()  # made-up rows in self.root
        self.fake, self.now, _ = isolate(self)
        self.env = {local_data.REPO_ENV_VAR: REPO, local_data.TOKEN_ENV_VAR: READ,
                    local_data.KEY_ENV_VAR: KEY_TEXT, local_data.MIN_TIME_ENV_VAR: FLOOR}

    def cli(self, *extra: str, key: str = KEY_TEXT, token: str = WRITE) -> tuple[int, str]:
        output = io.StringIO()
        env = {"LOTTO_BUNDLE_KEY": key, "LOTTO_STUDIO_BUNDLE_REPO": REPO,
               "LOTTO_STUDIO_BUNDLE_WRITE_TOKEN": token}
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(output), \
                contextlib.redirect_stderr(output):
            code = data_cli.main(["--data-dir", str(self.root), "publish", "--github",
                                  "--code-ref", SHA, *extra])
        return code, output.getvalue()

    def put(self, created_at: str) -> None:
        members = {n: (self.root / n).read_bytes() for n in bundle.MEMBERS}
        self.fake.file = bundle.pack(members, SHA, KEY, created_at)
        githubstore._CACHE.clear()  # as after the ten minutes or a restart

    def puts(self) -> int:
        return sum(method == "PUT" for method, _, _ in self.fake.requests)


class EndToEndTest(RepositoryBase):
    def test_publish_then_the_owner_reads_it(self) -> None:
        with ALLOWED:
            code, output = self.cli()
        self.assertEqual(code, 0, output)
        self.assertTrue(self.fake.file.startswith(bundle.HEADER))
        self.assertNotIn(b"999000001", self.fake.file)  # ciphertext only
        packed = bundle.unpack(self.fake.file, KEY, FLOOR)
        self.fake.requests.clear()
        before = fixtures.snapshot(self.server)
        app = self.remote("資料健康")
        self.assert_clean(app)
        shown = "\n".join(m.value for m in app.markdown)
        for part in ("遠端資料包", "防回放限制", "重新啟動", "資料截止日期"):
            self.assertIn(part, shown)
        facts = next(t.value for t in app.table if "建立時間（UTC）" in list(t.value.iloc[:, 0]))
        values = dict(zip(facts["項目"], (v.replace("\\", "") for v in facts["值"])))
        health = local_data.load_health(str(self.root), "L")
        self.assertEqual(values, {
            "建立時間（UTC）": packed.created_at,
            "固定最低時間（UTC）": FLOOR, "資料截止日期": health.latest})
        self.assertIn("a" * 64, "\n".join(c.value for c in app.code))  # source hashes
        self.assertIn("**打包程式版本**", [m.value for m in app.markdown])
        for value in (SHA, health.digest):  # whole, on a block that wraps
            block = next(c for c in app.code if c.value == value)
            self.assertTrue(block.proto.wrap_lines)
        self.assertIn("STALE", shown)
        stats = self.remote("歷史統計")
        self.assert_clean(stats)
        self.assertTrue(any("樣本 60 期" in i.value for i in stats.info))
        self.assertEqual(before, fixtures.snapshot(self.server))  # nothing written
        self.assertEqual({(m, p, h["authorization"]) for m, p, h in self.fake.requests},
                         {("GET", f"{FILE}?ref=main", f"Bearer {READ}")})
        self.assertEqual(len(self.fake.requests), 1)  # one fetch for both pages

    def test_nothing_is_requested_without_the_owner(self) -> None:
        self.put(FLOOR)
        cases = (({"is_logged_in": False}, owner_gate.NOT_LOGGED_IN),
                 (USER | {"email_verified": False}, owner_gate.UNVERIFIED),
                 (USER | {"email": "other@example.test"}, owner_gate.NOT_OWNER),
                 (USER | {"iat": 0}, owner_gate.STALE_LOGIN))
        for user, reason in cases:
            for page in ("策略選號", "歷史統計", "策略回測", "歷史對獎", "資料健康"):
                with self.subTest(reason=reason, page=page):
                    app = self.remote(page, user)
                    self.assert_clean(app)
                    self.assertIn(reason, [i.value for i in app.info])
        with mock.patch.dict(os.environ, self.env):  # no secrets at all
            self.assertEqual(local_data.current("L").problem, owner_gate.NOT_CONFIGURED)
            self.assertEqual(local_data.current_health("L").problem, owner_gate.NOT_CONFIGURED)
        self.assertEqual(self.fake.requests, [])

    def test_fail_closed_and_nothing_secret_is_shown_or_logged(self) -> None:
        self.put("2001-01-01T00:00:00Z")
        good = self.fake.file
        refusals = local_data.REFUSALS | local_data.REPO_REFUSALS
        other_key = base64.b64encode(bytes(32)).decode()
        other_token = "other-" + "o" * 30
        # (name, stored file, settings changed, message, requests expected)
        cases = (
            ("bad token", good, {local_data.TOKEN_ENV_VAR: other_token},
             refusals["StoreRefused"], 1),
            ("no token", good, {local_data.TOKEN_ENV_VAR: ""}, refusals["BadCredential"], 0),
            ("bad repo name", good, {local_data.REPO_ENV_VAR: "no-slash"},
             refusals["BadRepoName"], 0),
            ("no file", None, {}, refusals["NoBundle"], None),  # asked at every read
            ("tampered", good[:-1] + bytes([good[-1] ^ 1]), {},
             refusals["AuthenticationFailed"], 1),
            ("other key", good, {local_data.KEY_ENV_VAR: other_key},
             refusals["AuthenticationFailed"], 1),
            ("no key", good, {local_data.KEY_ENV_VAR: ""}, refusals["BadKey"], 0),
            ("no minimum", good, {local_data.MIN_TIME_ENV_VAR: ""}, refusals["BadMinTime"], 0),
            ("bad minimum", good, {local_data.MIN_TIME_ENV_VAR: "2001-01-01"},
             refusals["BadMinTime"], 0),
            ("below minimum", good, {local_data.MIN_TIME_ENV_VAR: "2001-01-01T00:00:01Z"},
             refusals["StaleBundle"], 1),
            ("both sources", good, {local_data.BUNDLE_ENV_VAR: str(self.server / "store")},
             local_data.BOTH_SOURCES, 0),
        )
        logged: list[str] = []
        handle = logging.Logger.handle

        def record(logger: logging.Logger, entry: logging.LogRecord) -> None:
            logged.append(logging.Formatter().format(entry))
            handle(logger, entry)

        output, shown = io.StringIO(), []
        with mock.patch.object(logging.Logger, "handle", record), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            for name, stored, changes, message, requests in cases:
                with self.subTest(name=name):
                    self.fake.file = stored
                    self.fake.requests.clear()
                    githubstore._CACHE.clear()
                    githubstore._HOLD.clear()
                    reader.MemoryFloor.newest = ""
                    app = self.remote("資料健康", env=self.env | changes)
                    self.assert_no_data(app, message)
                    if requests is None:
                        self.assertTrue(self.fake.requests)
                    else:
                        self.assertEqual(len(self.fake.requests), requests)
                    shown += [e.value for kind in (app.markdown, app.caption, app.info,
                                                   app.warning, app.error) for e in kind]
                    os.environ.pop(local_data.BUNDLE_ENV_VAR, None)
        everything = "\n".join([*shown, *logged, output.getvalue()])
        for secret in (READ, WRITE, other_token, KEY_TEXT, other_key, REPO,
                       REPO.split("/")[1], self.fake.url, "/repos/"):
            self.assertNotIn(secret, everything)

    def test_replay_of_an_older_bundle(self) -> None:
        def problem() -> str:
            with mock.patch.dict(os.environ, self.env), \
                    mock.patch.object(owner_gate, "reason", return_value=""):
                return local_data.current("L").problem

        stale = local_data.REPO_REFUSALS["StaleBundle"]
        self.put("2001-01-01T00:00:00Z")
        self.assertEqual(problem(), "")
        self.put("2001-02-01T00:00:00Z")
        self.assertEqual(problem(), "")
        self.put("2001-01-01T00:00:00Z")
        self.assertEqual(problem(), stale)
        self.put("2001-02-01T00:00:00Z")
        self.assertEqual(problem(), "")
        reader.MemoryFloor.newest = ""  # a restart: the residual risk the page states
        self.put("2001-01-01T00:00:00Z")
        self.assertEqual(problem(), "")
        reader.MemoryFloor.newest = ""
        self.env[local_data.MIN_TIME_ENV_VAR] = "2001-02-01T00:00:00Z"  # raised
        self.assertEqual(problem(), stale)
        self.put("9999-12-31T23:59:59Z")
        self.assertEqual(problem(), local_data.REFUSALS["FutureBundle"])
        self.assertEqual(reader.MemoryFloor.newest, "")

    def test_the_process_floor_only_moves_forward_across_threads(self) -> None:
        floor = reader.MemoryFloor(FLOOR)
        times = [f"2001-01-01T00:{n // 60:02d}:{n % 60:02d}Z" for n in range(400)]
        threads = [threading.Thread(target=floor.advance, args=(t,))
                   for t in times[::2] + times[1::2][::-1]]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(floor.read(), times[-1])
        floor.advance(times[0])
        self.assertEqual(reader.MemoryFloor(FLOOR).read(), times[-1])


class MinimumTimeTest(unittest.TestCase):
    def test_a_minimum_before_any_bundle_is_refused(self) -> None:
        for text in ("0115-12-25T00:00:00Z", "2026-11-30T23:59:59Z", "115-12-25T00:00:00Z"):
            with self.subTest(text=text), self.assertRaises(reader.BadMinTime):
                reader.MemoryFloor(text)
        self.assertEqual(reader.MemoryFloor("2026-12-25T00:00:00Z").minimum,
                         "2026-12-25T00:00:00Z")


class PublishTest(RepositoryBase):
    def status(self) -> list[str]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            data_cli.main(["--data-dir", str(self.root), "status"])
        return json.loads(output.getvalue())["problems"]

    def test_refused_while_transfer_is_not_authorised(self) -> None:
        with mock.patch.object(publish, "CLOUD_TRANSFER_ALLOWED", frozenset()):
            code, output = self.cli()
        self.assertEqual(code, 2)
        self.assertIn("DENIED", output)
        self.assertEqual(self.fake.requests, [])
        self.assertFalse((self.root / data_cli.PUBLISH_STATE).exists())
        self.assertNotIn("publish_failed", self.status())

    def test_unchanged_data_is_not_sent_again(self) -> None:
        with ALLOWED:
            self.assertEqual(self.cli()[0], 0)
            self.assertEqual(self.cli()[1].strip(), '{"unchanged": 1}')
            self.assertEqual(self.puts(), 1)
            fixtures.write(self.root, rows(DIRECT, 61, "L"), "L")  # a new draw
            self.assertEqual(self.cli()[0], 0)
            self.assertEqual(self.puts(), 2)
            self.assertEqual(self.cli("--force")[0], 0)
            self.assertEqual(self.puts(), 3)
            new_key = base64.b64encode(bytes(32)).decode()
            self.assertEqual(self.cli(key=new_key)[0], 0)
            self.assertEqual(self.puts(), 4)
        state = (self.root / data_cli.PUBLISH_STATE).read_text("utf-8")
        self.assertEqual(sorted(json.loads(state)), ["ok", "sent"])
        for secret in (new_key, WRITE, REPO):
            self.assertNotIn(secret, state)

    def test_a_failure_is_reported_without_secrets_and_sent_again(self) -> None:
        with ALLOWED:
            self.assertEqual(self.cli()[0], 0)
            for token, private in (("bad-" + "b" * 30, True), (WRITE, False)):
                with self.subTest(private=private):
                    githubstore._HOLD.clear()
                    self.fake.private = private
                    code, output = self.cli("--force", token=token)
                    self.assertEqual(code, 1)
                    self.assertIn("FAILED: publish", output)
                    for secret in (token, KEY_TEXT, REPO, self.fake.url):
                        self.assertNotIn(secret, output)
                    self.assertIn("publish_failed", self.status())
            githubstore._HOLD.clear()
            self.fake.private = True
            self.assertEqual(self.cli()[0], 0)  # not skipped after a failure
        self.assertEqual(self.puts(), 2)
        self.assertNotIn("publish_failed", self.status())

    def test_a_source_outside_a_non_empty_allow_list_is_a_failure(self) -> None:
        with ALLOWED:
            self.assertEqual(self.cli()[0], 0)
            self.assertNotIn("publish_failed", self.status())
            fixtures.write(self.root, rows("abstract:other", 61, "L"), "L")
            code, output = self.cli()
        self.assertEqual((code, self.puts()), (1, 1))
        self.assertIn("DENIED", output)
        self.assertIn("publish_failed", self.status())

    def test_a_run_killed_while_sending_is_sent_again(self) -> None:
        with ALLOWED:
            with mock.patch.object(githubstore.GitHubWriter, "_write",
                                   side_effect=KeyboardInterrupt), \
                    self.assertRaises(KeyboardInterrupt):
                self.cli()
            self.assertEqual(self.cli()[0], 0)
        self.assertEqual(self.puts(), 1)

    def test_a_published_bundle_can_be_restored(self) -> None:
        with ALLOWED:
            self.assertEqual(self.cli()[0], 0)
        path, target = self.server / "draws.lsbundle", self.server / "restored"
        path.write_bytes(self.fake.file)
        for key, code in ((base64.b64encode(bytes(32)).decode(), 1), (KEY_TEXT, 0)):
            output = io.StringIO()
            with mock.patch.dict(os.environ, {"LOTTO_BUNDLE_KEY": key}), \
                    contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                self.assertEqual(data_cli.main(["unpack", "--bundle", str(path),
                                                "--to", str(target)]), code)
            self.assertNotIn(key, output.getvalue())
            self.assertEqual(target.exists(), code == 0)
        for name in bundle.MEMBERS:
            self.assertEqual((target / name).read_bytes(), (self.root / name).read_bytes())
        self.assertEqual(json.loads(output.getvalue())["rows"],
                         {name: 60 for name in bundle.MEMBERS})
        with mock.patch.dict(os.environ, {"LOTTO_BUNDLE_KEY": KEY_TEXT}), \
                contextlib.redirect_stderr(io.StringIO()):  # never over an existing folder
            self.assertNotEqual(data_cli.main(["unpack", "--bundle", str(path),
                                               "--to", str(target)]), 0)

    def test_another_target_is_not_unchanged(self) -> None:
        state = self.server / "state.json"
        with ALLOWED:
            sent = [publish.publish(self.root, self.store, KEY_TEXT, SHA, state, target)
                    for target in ("a/one", "a/one", "a/two")]
        self.assertEqual(["unchanged" in result for result in sent], [False, True, False])


class NasPublishTest(unittest.TestCase):
    def run_once(self, configured: bool, codes: list[int]) -> tuple[int, list[str]]:
        calls: list[list[str]] = []

        def fake(command: list[str], timeout: float) -> SimpleNamespace:
            calls.append(command)
            return SimpleNamespace(returncode=codes[len(calls) - 1])

        env = {"LOTTO_CODE_SHA": SHA, "LOTTO_CODE_DIGEST": nas_run.code_digest(fixtures.ROOT),
               "LOTTO_DATA_DIR": "/abstract"}
        if configured:
            env["LOTTO_STUDIO_BUNDLE_REPO"] = REPO
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            code = nas_run.run_once(env, fixtures.ROOT, fake)
        self.errors = errors.getvalue()
        for command in calls:  # no setting reaches a command line
            self.assertNotIn(REPO, command)
        return code, [c[6] for c in calls]

    def test_publish_runs_only_when_configured_and_a_refusal_is_no_failure(self) -> None:
        self.assertEqual(self.run_once(False, [0, 0]), (0, ["update", "snapshot"]))
        steps = ["update", "snapshot", "publish"]
        for update, published, result in ((0, 0, 0), (0, 2, 0), (4, 2, 4), (0, 1, 1),
                                          (4, 0, 4)):
            with self.subTest(update=update, publish=published):
                self.assertEqual(self.run_once(True, [update, 0, published]), (result, steps))
                self.assertEqual("not authorised" in self.errors, published == 2)
        self.assertEqual(self.run_once(True, [0, 1]), (1, ["update", "snapshot"]))
        # a failed update is reported to the app; what it returns stays the update's code
        for update, published in ((2, 0), (1, 0), (1, 1), (2, 2)):
            with self.subTest(failed_update=update, publish=published):
                self.assertEqual(self.run_once(True, [update, published]),
                                 (update, ["update", "publish"]))
        self.assertEqual(self.run_once(False, [2]), (2, ["update"]))

    def test_a_day_with_nothing_due_repeats_only_the_publish(self) -> None:
        for repo, expected in (("", ["due"]), (REPO, ["due", "publish"])):
            calls: list[str] = []

            def fake(command: list[str], timeout: float) -> SimpleNamespace:
                calls.append(command[6])
                return SimpleNamespace(returncode=0)

            env = {"LOTTO_CODE_SHA": SHA, "LOTTO_DATA_DIR": "/abstract",
                   "LOTTO_CODE_DIGEST": nas_run.code_digest(fixtures.ROOT),
                   "LOTTO_STUDIO_BUNDLE_REPO": repo}
            with self.subTest(repo=repo), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(nas_run.run_scheduled(env, fixtures.ROOT, fake), 0)
                self.assertEqual(calls, expected)

    def test_publishing_needs_only_what_the_nas_installs(self) -> None:
        blocked = ("streamlit", "httpx", "authlib", "pyarrow", "altair", "requests")
        script = (
            "import sys\n"
            f"sys.modules.update(dict.fromkeys({blocked!r}))  # importing them now fails\n"
            f"sys.path.insert(0, {str(fixtures.ROOT / 'src')!r})\n"
            "import lotto_studio.data.githubstore\n")
        done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        for name in ("cryptography", "cffi", "pycparser"):
            self.assertIn(name, nas_run.DATA_PACKAGES)


class ComposeTest(unittest.TestCase):
    def test_publish_settings_are_optional_and_hold_no_value(self) -> None:
        text = (fixtures.ROOT / "deploy" / "nas" / "compose.yml").read_text("utf-8")
        for name in ("LOTTO_STUDIO_BUNDLE_REPO", "LOTTO_STUDIO_BUNDLE_WRITE_TOKEN",
                     "LOTTO_BUNDLE_KEY"):
            self.assertIn(f"{name}: ${{{name}:-}}", text)


if __name__ == "__main__":
    unittest.main()

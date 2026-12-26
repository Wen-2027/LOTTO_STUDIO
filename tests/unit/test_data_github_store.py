"""The bundle in a private GitHub repository (T-81, D-063), against a FAKE server.

Every request goes to a server of this test on 127.0.0.1; the fixed host is patched
and nothing outside is contacted. No draw record is built (D-086): the data files hold
no period, and publish()'s row reader is replaced by one that yields a source id only.
The repository, the tokens, the key and the owner are made up; the transfer allow list
is patched here only.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pandas as pd

import test_ui_local_data as fixtures
from test_ui_attribution import DIRECT
from test_ui_remote_data import FLOOR, KEY, KEY_TEXT, REPO, SHA, RemoteBase, decrypted

sys.path.append(str(fixtures.ROOT / "scripts"))
sys.path.append(str(fixtures.ROOT / "deploy" / "nas"))

import data_cli  # noqa: E402
import nas_run  # noqa: E402
from lotto_studio.data import (blobstore, bundle, githubstore, publish,  # noqa: E402
                               reader)

READ, WRITE = "read-" + "r" * 30, "write-" + "w" * 30  # test values only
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
                  mock.patch.dict(githubstore._HOLD, clear=True),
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

    def put(self, token: str = WRITE) -> None:
        githubstore.GitHubWriter(REPO, token).put(cleared(b"blob"))

    def test_host_is_fixed_and_settings_are_checked_before_any_request(self) -> None:
        source = Path(githubstore.__file__).read_text("utf-8")
        self.assertIn('API = "https://api.github.com"', source)
        self.assertNotIn("environ", source)
        for repo in ("", "name", "a/b/c", "owner/..", "owner/.", "o wner/x", "owner/x?y",
                     "https://example.invalid/x"):
            with self.subTest(repo=repo), self.assertRaises(githubstore.BadRepoName):
                githubstore.GitHubWriter(repo, WRITE)
        for token in ("", " ", "a b", "a\r\nX-Header: 1", "權杖"):
            with self.subTest(token=token), self.assertRaises(githubstore.BadCredential):
                githubstore.GitHubWriter(REPO, token)
        self.assertEqual(self.fake.requests, [])

    def test_request_headers(self) -> None:
        self.put()
        for _, _, headers in self.fake.requests:
            self.assertEqual((headers["authorization"], headers["user-agent"]),
                             (f"Bearer {WRITE}", githubstore.USER_AGENT))
        for word in ("lotto", "wen", REPO.split("/")[0]):
            self.assertNotIn(word, githubstore.USER_AGENT.lower())

    def test_bounded_retry_with_backoff_and_retry_after(self) -> None:
        self.fake.answers = [(503, {}, b""), (500, {}, b"")]
        self.put()
        self.assertEqual((self.fake.calls()[:3], self.slept), ([f"GET /repos/{REPO}"] * 3,
                                                               [1.0, 2.0]))
        self.slept.clear()
        self.fake.answers = [(429, {"Retry-After": "7"}, b"")]
        self.put()
        self.assertEqual(self.slept, [7.0])
        self.fake.requests.clear()
        self.fake.answers = [(502, {}, b"")] * 3
        for _ in range(2):  # the second is held, not asked again
            with self.assertRaises(githubstore.StoreUnavailable):
                self.put()
        self.assertEqual(len(self.fake.requests), githubstore.ATTEMPTS)
        self.now[0] += githubstore.HOLD_SECONDS
        self.put()

    def test_a_long_wait_or_a_refusal_is_not_retried(self) -> None:
        cases = (
            (429, {"Retry-After": "900"}, githubstore.StoreBusy, 900),
            (503, {"Retry-After": "soon"}, githubstore.StoreUnavailable, 3600),
            (401, {}, githubstore.StoreRefused, 60),
            (403, {}, githubstore.StoreRefused, 60),
            (403, {"Retry-After": "120"}, githubstore.StoreBusy, 120),
            (403, {"X-RateLimit-Remaining": "0"}, githubstore.StoreBusy, 60),
            (451, {}, githubstore.StoreUnavailable, 60),
        )
        for status, headers, error, hold in cases:
            with self.subTest(status=status, headers=headers):
                githubstore._HOLD.clear()
                self.fake.requests.clear()
                self.fake.answers = [(status, headers, b"")]
                for wait in (0, hold - 1):  # honoured: nothing is asked in between
                    self.now[0] += wait
                    with self.assertRaises(error):
                        self.put()
                self.assertEqual((len(self.fake.requests), self.slept), (1, []))
                self.now[0] += 1
                self.put()

    def test_no_answer_and_half_an_answer(self) -> None:
        self.fake.answers = [(200, {"Content-Length": "99"}, b"half")]
        self.put()  # asked again
        self.assertEqual(self.fake.calls()[:2], [f"GET /repos/{REPO}"] * 2)
        with mock.patch.object(githubstore, "API", "http://127.0.0.1:1"), \
                self.assertRaisesRegex(githubstore.StoreUnavailable, "^no answer"):
            self.put()

    def test_a_redirect_is_never_followed(self) -> None:
        other = FakeGitHub(self)
        for status in (301, 302, 303, 307, 308):
            with self.subTest(status=status):
                githubstore._HOLD.clear()
                self.fake.answers = [(status, {"Location": f"{other.url}{FILE}"}, b"")]
                with self.assertRaises(githubstore.StoreRedirected):
                    self.put()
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


def source_only(content: bytes) -> pd.DataFrame:
    """Stands in for publish()'s row reader: a source id and nothing else. It is the id the
    file names as "source:ID", otherwise DIRECT."""
    name = content[7:].decode() if content.startswith(b"source:") else DIRECT
    return pd.DataFrame({"source_id": [name]}, dtype="string")


class RepositoryBase(RemoteBase):
    """The app and the CLI set to the fake private repository."""

    def setUp(self) -> None:
        super().setUp()  # data files without any period in self.root
        self.fake, self.now, _ = isolate(self)
        patch = mock.patch.object(publish, "load_canonical", source_only)
        patch.start()
        self.addCleanup(patch.stop)

    def cli(self, *extra: str, key: str = KEY_TEXT, token: str = WRITE) -> tuple[int, str]:
        output = io.StringIO()
        env = {"LOTTO_BUNDLE_KEY": key, "LOTTO_STUDIO_BUNDLE_REPO": REPO,
               "LOTTO_STUDIO_BUNDLE_WRITE_TOKEN": token}
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(output), \
                contextlib.redirect_stderr(output):
            code = data_cli.main(["--data-dir", str(self.root), "publish", "--github",
                                  "--code-ref", SHA, *extra])
        return code, output.getvalue()

    def puts(self) -> int:
        return sum(method == "PUT" for method, _, _ in self.fake.requests)


class EndToEndTest(RepositoryBase):
    def test_publish_then_a_browser_brings_it(self) -> None:
        with ALLOWED:
            code, output = self.cli()
        self.assertEqual(code, 0, output)
        # the setting of the app is what the command printed
        self.assertEqual(json.loads(output)["verify_key"], bundle.verify_key(KEY))
        self.assertNotIn(KEY_TEXT, output)
        self.assertTrue(self.fake.file.startswith(bundle.HEADER))
        self.assertNotIn(b"content_sha256", self.fake.file)  # ciphertext only
        self.assertEqual(bundle.unpack(self.fake.file, KEY, FLOOR).code_sha, SHA)
        self.fake.requests.clear()
        app = self.remote("資料健康", decrypted(self.fake.file))
        self.assert_no_data(app, fixtures.EMPTY)  # accepted and read: it holds no period
        self.assertEqual(self.fake.requests, [])  # the server itself asks GitHub nothing


class FloorTest(unittest.TestCase):
    def setUp(self) -> None:
        patch = mock.patch.object(reader.MemoryFloor, "newest", "")
        patch.start()
        self.addCleanup(patch.stop)

    def test_it_only_moves_forward_across_threads(self) -> None:
        minimum = "2026-12-25T00:00:00Z"
        floor = reader.MemoryFloor(minimum)
        self.assertEqual(floor.read(), minimum)
        times = [f"2027-01-01T00:{n // 60:02d}:{n % 60:02d}Z" for n in range(400)]
        threads = [threading.Thread(target=floor.advance, args=(t,))
                   for t in times[::2] + times[1::2][::-1]]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(floor.read(), times[-1])
        floor.advance(times[0])
        self.assertEqual(reader.MemoryFloor(minimum).read(), times[-1])

    def test_a_minimum_before_any_bundle_is_refused(self) -> None:
        for text in ("", "2027-01-01", "0115-12-25T00:00:00Z", "2026-11-30T23:59:59Z",
                     "115-12-25T00:00:00Z"):
            with self.subTest(text=text), self.assertRaises(reader.BadMinTime):
                reader.MemoryFloor(text)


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
            self.assertEqual(json.loads(self.cli()[1]),
                             {"unchanged": 1, "verify_key": bundle.verify_key(KEY)})
            self.assertEqual(self.puts(), 1)
            fixtures.write(self.root, b"abstract 2", "L")  # the file changed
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
            fixtures.write(self.root, b"source:abstract:other", "L")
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
                         {name: 0 for name in bundle.MEMBERS})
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

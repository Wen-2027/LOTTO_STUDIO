"""The draw files in private GitHub repositories (T-81, D-063, D-097).

Ciphertext in the data repository, and the signed plaintext of the same checked rows in
a second private repository, through the contents API of one fixed host. GitHubWriter is
the NAS's: BlobStore.put gives it only what publish() produced, and it writes only to a
repository that reports itself private. GitHubReader is the app's, for that second
repository only (D-101): GET, no write, a token that may read that one repository. The
data repository is still read in the browser (ui/remote.js, D-081).
A redirect is never followed, so the token reaches no other host. No error message
holds the token, the repository name or a URL.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import re
import time
import urllib.error
import urllib.request
from email.message import Message

from .blobstore import BUNDLE_NAME, BlobStore
from .bundle import MAX_BUNDLE, BundleError
from .fetch import parse_retry_after

API = "https://api.github.com"  # tests patch it; never taken from settings
BRANCH = "main"
DEPLOY_NAME = "private_data/draws.signed"  # in the app's private deployment repository (D-097)
CODE_REPO = "wen-2027/lotto_studio"  # the public code repository: never a data store
USER_AGENT = "bundle-client/1"  # names neither the project nor a person
ATTEMPTS = 3  # for network errors, 429 and 5xx; a refusal is never retried
BACKOFF = 1.0  # seconds, doubled each time
HOLD_SECONDS = 60  # no request after a failure that gave no time of its own
MAX_HOLD = 3600
OBJECT = "application/vnd.github.object+json"
RAW = "application/vnd.github.raw+json"  # the file itself, not a JSON envelope
_REPO = re.compile(r"[A-Za-z0-9-]{1,39}/(?!\.{1,2}$)[A-Za-z0-9._-]{1,100}")
_TOKEN = re.compile(r"[\x21-\x7e]{1,255}")  # no space or control character in a header
_HOLD: dict[tuple[str, ...], tuple[float, type["StoreError"]]] = {}  # (until, why)
_sleep, _clock = time.sleep, time.monotonic


class StoreError(BundleError):
    pass


class BadRepoName(StoreError):
    pass


class BadCredential(StoreError):
    pass


class PublicRepository(StoreError):
    pass


class StoreRefused(StoreError):
    pass


class StoreBusy(StoreError):
    pass


class StoreRedirected(StoreError):
    pass


class StoreUnavailable(StoreError):
    pass


class StoreAnsweredNo(StoreUnavailable):
    """A definite answer that no retry changes."""


def check_repo_name(repo: str) -> None:
    if not _REPO.fullmatch(repo) or repo.lower() == CODE_REPO:
        raise BadRepoName("the repository setting is not owner/name of a data store")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object) -> None:
        return None  # urllib then raises the 3xx as an HTTPError


class _GitHubStore(BlobStore):
    timeout = 15.0  # seconds for each network operation
    max_wait = 10.0  # a longer Retry-After is not slept through

    def __init__(self, repo: str, token: str) -> None:
        repo, token = repo.strip(), token.strip()
        if not _REPO.fullmatch(repo):
            raise BadRepoName("the repository setting is not owner/name")
        if not _TOKEN.fullmatch(token):
            raise BadCredential("the access token is missing or badly formed")
        self.repo, self._token = repo, token
        self._key = (API, repo.lower(), hashlib.sha256(token.encode()).hexdigest())
        self._path = f"/repos/{repo}/contents/{BUNDLE_NAME}"

    def _once(self, method: str, path: str, headers: dict[str, str], body: bytes | None,
              limit: int) -> tuple[int, Message, bytes]:
        request = urllib.request.Request(API + path, data=body, headers=headers, method=method)
        request.add_unredirected_header("Authorization", f"Bearer {self._token}")
        try:
            with urllib.request.build_opener(_NoRedirect).open(
                    request, timeout=self.timeout) as response:
                data = response.read(limit)
                length = response.headers.get("Content-Length", "")
                if length.isdigit() and len(data) < min(int(length), limit):
                    raise http.client.IncompleteRead(b"")  # never cache half a bundle
                return response.status, response.headers, data
        except urllib.error.HTTPError as exc:
            with exc:
                return exc.code, exc.headers, b""
        except (OSError, http.client.HTTPException):
            return 0, Message(), b""  # no answer

    def _stop(self, error: type[StoreError], seconds: float, status: int) -> StoreError:
        _HOLD[self._key] = (_clock() + min(seconds, MAX_HOLD), error)
        return error(f"the repository service answered HTTP {status}" if status
                     else "no answer from the repository service")

    def _call(self, method: str, path: str, accept: str, limit: int,
              body: bytes | None = None) -> tuple[int, Message, bytes]:
        """An answer with 2xx, 404, 409 or 422; everything else raises."""
        until, error = _HOLD.get(self._key, (0.0, StoreError))
        if _clock() < until:
            raise error("on hold after an earlier answer; nothing requested")
        headers = {"Accept": accept, "User-Agent": USER_AGENT,
                   "X-GitHub-Api-Version": "2022-11-28"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        for attempt in range(ATTEMPTS):
            status, answered, data = self._once(method, path, headers, body, limit)
            if 200 <= status < 300 or status in (404, 409, 422):
                return status, answered, data
            wait = parse_retry_after(answered.get("Retry-After"))
            if status in (401, 403):
                limited = wait is not None or answered.get("X-RateLimit-Remaining") == "0"
                raise self._stop(StoreBusy if limited else StoreRefused,
                                 wait or HOLD_SECONDS, status)
            if 300 <= status < 400:
                raise self._stop(StoreRedirected, HOLD_SECONDS, status)
            if status and status != 429 and status < 500:
                raise self._stop(StoreAnsweredNo, HOLD_SECONDS, status)
            if status == 429 and wait is None:
                wait = HOLD_SECONDS
            if attempt == ATTEMPTS - 1 or (wait or 0) > self.max_wait:
                break
            _sleep(max(wait or 0, BACKOFF * 2 ** attempt))
        raise self._stop(StoreBusy if status == 429 else StoreUnavailable,
                         wait or HOLD_SECONDS, status)


class GitHubWriter(_GitHubStore):
    """For the NAS. It creates or replaces the one bundle file, nothing else."""

    timeout = 120.0
    max_wait = 60.0

    def __init__(self, repo: str, token: str, name: str = BUNDLE_NAME) -> None:
        super().__init__(repo, token)
        if self.repo.lower() == CODE_REPO:
            raise PublicRepository("the public code repository is never a data store")
        self._path = f"/repos/{self.repo}/contents/{name}"

    def _read(self, limit: int) -> bytes | None:
        raise StoreError("this store is write only")

    def _json(self, path: str, accept: str) -> tuple[int, dict[str, object]]:
        status, _, data = self._call("GET", path, accept, 2 * MAX_BUNDLE)
        if status == 404:
            return status, {}
        try:
            answer = json.loads(data)
        except (ValueError, RecursionError):
            answer = None
        if status != 200 or not isinstance(answer, dict):
            raise StoreUnavailable(f"unexpected answer, HTTP {status}")
        return status, answer

    def _write(self, blob: bytes) -> None:
        status, repository = self._json(f"/repos/{self.repo}", "application/vnd.github+json")
        if status == 404:
            raise StoreRefused("the token cannot see the repository")
        if not (repository.get("private") is True
                and str(repository.get("full_name", "")).lower() == self.repo.lower()):
            raise PublicRepository("the repository does not report itself private")
        content = base64.b64encode(blob).decode("ascii")
        for _ in range(2):  # once more if the file changed in between
            status, current = self._json(f"{self._path}?ref={BRANCH}", OBJECT)
            change = {"message": "update bundle", "content": content, "branch": BRANCH}
            if status == 200:
                change["sha"] = str(current.get("sha", ""))
            status = self._call("PUT", self._path, "application/vnd.github+json", 2 * MAX_BUNDLE,
                                body=json.dumps(change).encode())[0]
            if status in (200, 201):
                return
            if status not in (409, 422):
                break
        raise StoreUnavailable(f"the bundle was not stored, HTTP {status}")


class GitHubReader(_GitHubStore):
    """For the app. It reads the one deploy file, nothing else (D-101)."""

    def __init__(self, repo: str, token: str) -> None:
        super().__init__(repo, token)
        check_repo_name(self.repo)
        self._path = f"/repos/{self.repo}/contents/{DEPLOY_NAME}"

    def _read(self, limit: int) -> bytes | None:
        status, _, data = self._call("GET", f"{self._path}?ref={BRANCH}", RAW, limit)
        if status == 404:  # not written yet, or the token cannot see the repository
            return None
        if status != 200:
            raise StoreUnavailable(f"unexpected answer, HTTP {status}")
        return data

    def _write(self, blob: bytes) -> None:
        raise StoreError("this store is read only")

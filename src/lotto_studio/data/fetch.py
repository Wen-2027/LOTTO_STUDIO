"""Polite HTTPS downloader for authorised hosts only (standard library).

Rules: allowlisted hosts (redirects included), 401/403/451 stop at once, bounded
exponential backoff for transient errors, minimum spacing between requests, size
cap, honest User-Agent, system proxy settings left as they are. A body is only
returned when its completeness is proven (Content-Length or chunked framing).
"""
from __future__ import annotations

import email.utils
import http.client
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Callable

# Hosts whose content we may store (ARCHITECTURE section 4). Changing this list is
# a data-rights decision, not a code tweak. CDN_HOST: D-031（私人下載、保存、
# 驗證、分析；授權未完全核實）；never commit or publish.
CDN_HOST = "cdn.taiwanlottery.com.tw"
# The issuer's result page (T-31, daily.py): latest draws only, that one page.
DAILY_HOST = "lotto.ctbcbank.com"
DAILY_URL = f"https://{DAILY_HOST}/result_all.htm"
ALLOWED_HOSTS: frozenset[str] = frozenset(
    {"data.gov.tw", "gaze.nta.gov.tw", CDN_HOST, DAILY_HOST})
# On the CDN only the files dataset 72921 links to (and robots.txt).
_PATHS = {
    CDN_HOST: re.compile(r"/robots\.txt|/app/FilesForDownload/Download/LottoResult/[0-9]{4}\.zip"),
    DAILY_HOST: re.compile(r"/robots\.txt|/result_all\.htm")}
INDEX_URL = "https://gaze.nta.gov.tw/dntmb/OpenData/csvDw?ntaCode=D423F"
# The agency's API (its answer for 2026 was handed over by the Owner, T-72): the
# download link of one ROC year, not draws. Its gameType holds the issuing bank.
YEAR_INDEX_URL = "https://gaze.nta.gov.tw/ntaOpenApi/restful/D423F?syear={year}&limit=100"
METADATA_URL = "https://data.gov.tw/api/v2/rest/dataset/72921"
# The platform's own converted copy of the index (the URL its dataset page loads).
# It is a snapshot, not live; md5_url may change when the platform re-converts.
PLATFORM_INDEX_URL = ("https://data.gov.tw/qc_download/dq_download_json.php"
                      "?nid=72921&md5_url=40557756e985e1f69a29a825f5cde93f")
USER_AGENT = "lotto-studio-data/0.1"
DAILY_USER_AGENT = "draw-result-reader/0.1"  # condition of use: names no project or person
MAX_BYTES = 20_000_000
RETRY_STATUS: frozenset[int] = frozenset({429, 500, 502, 503, 504})


class FetchError(RuntimeError):
    """Download failed; nothing was saved. ``status`` is the HTTP code, if any.

    ``retry_after`` is how many seconds the server asked us to wait: None if it
    did not say, infinity if it did in a form we cannot read.
    """

    def __init__(
        self, message: str, status: int | None = None, retry_after: float | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class AccessDenied(FetchError):
    """The site or the policy refused access. Never retry or route around."""


def parse_retry_after(value: str | None, now: datetime | None = None) -> float | None:
    """Seconds from a Retry-After header (delta-seconds or HTTP-date)."""
    if value is None:
        return None
    text = value.strip()
    if re.fullmatch(r"[0-9]{1,10}", text):
        return float(text)
    try:
        when = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError, OverflowError):
        return math.inf
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - (now or datetime.now(timezone.utc))).total_seconds())


def check_url(url: str) -> str:
    """Return the URL if it is HTTPS on an allowed host and path, else AccessDenied."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise AccessDenied(f"host or scheme not authorised: {parts.scheme}://{parts.hostname}")
    paths = _PATHS.get(parts.hostname)
    if paths and (parts.netloc != parts.hostname or parts.query
                  or not paths.fullmatch(parts.path)):
        raise AccessDenied(f"path not authorised on {parts.hostname}: {parts.path}")
    return url


def user_agent(url: str) -> str:
    return DAILY_USER_AGENT if urllib.parse.urlsplit(url).hostname == DAILY_HOST else USER_AGENT


class _GuardedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        check_url(newurl)
        hosts = {urllib.parse.urlsplit(url).hostname for url in (req.full_url, newurl)}
        if DAILY_HOST in hosts:  # one read is one request; anything else needs a person
            raise AccessDenied(f"redirect to or from {DAILY_HOST} not followed")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _default_open(url: str, timeout: float):  # type: ignore[no-untyped-def]
    opener = urllib.request.build_opener(_GuardedRedirect)
    request = urllib.request.Request(url, headers={"User-Agent": user_agent(url)})
    return opener.open(request, timeout=timeout)


def _read_complete(response) -> bytes:  # type: ignore[no-untyped-def]
    """Read the whole body or raise; ``read(n)`` returns short bodies silently."""
    headers = response.headers
    encoding = headers.get("Transfer-Encoding")
    # http.client de-chunks only on this exact value (any letter case). Anything
    # else ("gzip, chunked", "xchunked") would leave framing we cannot verify.
    chunked = encoding is not None and encoding.lower() == "chunked"
    if encoding is not None and not chunked:
        raise FetchError(f"unsupported Transfer-Encoding: {encoding!r}")
    declared = None if chunked else (headers.get("Content-Length") or "").strip()
    if declared is not None and not (declared.isascii() and declared.isdigit()):
        # Without a length, a cut connection looks exactly like a complete body.
        raise FetchError("completeness unverifiable: no valid Content-Length or chunking")
    if declared is not None and int(declared) > MAX_BYTES:
        raise FetchError(f"response larger than {MAX_BYTES} bytes")
    body = response.read(MAX_BYTES + 1)  # truncated chunked bodies raise IncompleteRead
    if len(body) > MAX_BYTES:
        raise FetchError(f"response larger than {MAX_BYTES} bytes")
    if declared is not None and len(body) != int(declared):
        raise http.client.IncompleteRead(body, int(declared) - len(body))
    if not body:
        raise FetchError("empty response")
    return body


class Fetcher:
    """Rate-limited downloader. ``opener`` and ``sleep`` are injectable for tests."""

    def __init__(
        self,
        opener: Callable = _default_open,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        min_interval: float = 2.0,
        timeout: float = 30.0,
        attempts: int = 3,
    ) -> None:
        self._open, self._sleep, self._clock = opener, sleep, clock
        self.min_interval, self.timeout, self.attempts = min_interval, timeout, attempts
        self._last: float | None = None
        self.last_modified: str | None = None  # header of the last complete reply

    def _throttle(self) -> None:
        if self._last is not None:
            wait = self.min_interval - (self._clock() - self._last)
            if wait > 0:
                self._sleep(wait)
        self._last = self._clock()

    def get(self, url: str) -> bytes:
        check_url(url)
        self.last_modified = None
        parts = urllib.parse.urlsplit(url)
        where = f"{parts.hostname}{parts.path}"  # so that a log entry names the site
        error, status, wait = "", None, None
        for attempt in range(self.attempts):
            self._throttle()
            delay = 2.0 ** (attempt + 1)
            try:
                with self._open(url, self.timeout) as response:
                    body = _read_complete(response)
                    self.last_modified = response.headers.get("Last-Modified")
                    return body
            except urllib.error.HTTPError as exc:
                if exc.code in (401, 403, 407, 451):
                    raise AccessDenied(f"HTTP {exc.code} at {where}; stopping") from exc
                wait = parse_retry_after((exc.headers or {}).get("Retry-After"))
                if exc.code not in RETRY_STATUS:
                    raise FetchError(f"HTTP {exc.code} at {where}", exc.code, wait) from exc
                if wait is not None:
                    if wait > 60:
                        raise FetchError(f"{where} asks to wait {wait:.0f}s; stopping",
                                         exc.code, wait) from exc
                    delay = max(delay, wait)
                error, status = f"HTTP {exc.code}", exc.code
            except (OSError, http.client.HTTPException) as exc:
                # A refused proxy tunnel is a policy denial, not a transient fault.
                if "Tunnel connection failed: 40" in str(exc):
                    raise AccessDenied(str(exc)) from exc
                error, status, wait = f"{type(exc).__name__}: {exc}", None, None
            if attempt + 1 < self.attempts:
                self._sleep(delay)
        raise FetchError(f"{self.attempts} attempts failed at {where}, last: {error}", status, wait)

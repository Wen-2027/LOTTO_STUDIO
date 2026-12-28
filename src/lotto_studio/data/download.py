"""Sequential, polite download of the yearly ZIPs linked from dataset 72921.

robots.txt comes first. A missing file (404/410) means no rules; a refusal or a
server error means stop (RFC 9309: unreachable robots.txt = disallow all).
"""
from __future__ import annotations

import hashlib
import json
import re
import urllib.parse
from pathlib import Path

from .archive import ArchiveError, read_members
from .fetch import (
    CDN_HOST, MAX_BYTES, AccessDenied, FetchError, Fetcher, check_url, user_agent)
from .robots import Robots, RobotsError
from .store import save_raw

SOURCE_ID = "tlc:72921-linked-zip"
# The same files handed over by the Owner: origin is claimed, not observed.
OWNER_SOURCE_ID = "tlc:72921-linked-zip:owner_supplied"
_ORIGIN_PREFIX = {SOURCE_ID: f"https://{CDN_HOST}/",
                  OWNER_SOURCE_ID: f"owner_supplied:https://{CDN_HOST}/"}
MIN_INTERVAL = 5.0
MAX_CRAWL_DELAY = 60.0
# D-030: an Issue comment of this repository recording the Owner's hand-over.
_DECISION = re.compile(
    r"https://github\.com/(?i:Wen-2027/LOTTO_STUDIO)/issues/[1-9][0-9]*#issuecomment-[1-9][0-9]*")


def robots_rules(fetcher: Fetcher, url: str) -> Robots:
    parts = urllib.parse.urlsplit(url)
    try:
        raw = fetcher.get(f"{parts.scheme}://{parts.netloc}/robots.txt")
    except FetchError as exc:
        if exc.status not in (404, 410):
            raise
        raw = b""
    try:
        return Robots(raw, user_agent(url))
    except RobotsError as exc:
        raise AccessDenied(f"robots.txt of {parts.netloc} unreadable: {exc}") from exc


def known_origins(data_dir: Path) -> dict[str, str]:
    """``origin URL -> sha256`` of the latest snapshot that is still on disk."""
    manifest = data_dir / "manifest.jsonl"
    if not manifest.exists():
        return {}
    entries = [json.loads(line) for line in manifest.read_text("utf-8").splitlines() if line]
    return {e["origin"]: e["sha256"] for e in entries
            if (data_dir / "raw" / f"{e['sha256']}.bin").exists()}


def is_decision_url(text: str) -> bool:
    """Form check only, see ``register_owner_supplied``."""
    return bool(_DECISION.fullmatch(text))


def register_owner_supplied(
    data_dir: Path, raw: bytes, claimed_url: str, decision: str
) -> Path:
    """Record a ZIP the Owner fetched by hand. Nothing is requested from the site.

    ``decision`` is checked for form only: whether the comment exists and really
    records this hand-over is for the audit to verify.
    """
    if not _DECISION.fullmatch(decision):
        raise ValueError("--decision must be an Issue comment URL of this repository")
    check_url(claimed_url)
    parts = urllib.parse.urlsplit(claimed_url)
    if parts.hostname != CDN_HOST or not parts.path.endswith(".zip"):
        raise ValueError("claimed URL must be a yearly ZIP on the official CDN")
    if len(raw) > MAX_BYTES:
        raise ValueError(f"file larger than {MAX_BYTES} bytes")
    read_members(raw)
    return save_raw(data_dir, raw, OWNER_SOURCE_ID, f"owner_supplied:{claimed_url}",
                    claimed_url=claimed_url, acquired_by="Owner", platform_download=False,
                    decision=decision)


def read_recorded(data_dir: Path, sha256: str) -> tuple[bytes, str]:
    """Return ``(zip bytes, source id)`` only for a recorded download or registration."""
    manifest = data_dir / "manifest.jsonl"
    lines = manifest.read_text("utf-8").splitlines() if manifest.exists() else []
    found = {e["source_id"] for e in (json.loads(line) for line in lines if line)
             if e["sha256"] == sha256 and e["source_id"] in _ORIGIN_PREFIX
             and e["origin"].startswith(_ORIGIN_PREFIX[e["source_id"]])
             and (e["source_id"] != OWNER_SOURCE_ID
                  or _DECISION.fullmatch(str(e.get("decision", ""))))}
    if not found:
        raise ValueError(f"no download or registration record for sha256 {sha256}")
    raw = (data_dir / "raw" / f"{sha256}.bin").read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha256:
        raise ValueError("stored file does not match its recorded sha256")
    # A direct download is stronger evidence than a registration of the same bytes.
    return raw, SOURCE_ID if SOURCE_ID in found else OWNER_SOURCE_ID


def _one_file_only(exc: Exception) -> bool:
    """A file that is not there, or is no usable ZIP, says nothing about the other years.
    Anything else (a refusal, a rate limit, a wait, a server or network error) ends the run."""
    if isinstance(exc, FetchError):
        return (not isinstance(exc, AccessDenied) and exc.status in (404, 410)
                and exc.retry_after is None)
    return isinstance(exc, ArchiveError)


def download_years(
    fetcher: Fetcher, links: dict[str, str], data_dir: Path, refresh: frozenset[str],
    failed: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """Fetch ``{year: url}`` in order. Stops at the first refusal or failure.

    With ``failed``, a failure of one file alone (``_one_file_only``) is added there and
    the other years go on; a copy of that year already stored is kept. It is still raised
    if no year is left at all.

    Each ZIP is checked before it is saved, so a bad file never enters raw/. A year the
    Owner handed over counts as stored: it is not fetched again, and stays marked so.
    """
    if not links:
        raise ValueError("no links to download")
    # Every host is consulted before the first file of any host is requested.
    rules = {netloc: robots_rules(fetcher, url) for netloc, url in
             {urllib.parse.urlsplit(u).netloc: u for u in links.values()}.items()}
    delay = max(r.crawl_delay for r in rules.values())
    if delay > MAX_CRAWL_DELAY:
        raise AccessDenied(f"robots.txt asks for {delay}s between requests; stopping")
    fetcher.min_interval = max(fetcher.min_interval, MIN_INTERVAL, delay)
    have = known_origins(data_dir)
    done: list[dict[str, str]] = []
    first: Exception | None = None
    for year, url in links.items():
        stored = have.get(url) or have.get(f"owner_supplied:{url}")
        if stored and year not in refresh:
            done.append({"year": year, "sha256": stored, "state": "kept"})
            continue
        if not rules[urllib.parse.urlsplit(url).netloc].can_fetch(url):
            raise AccessDenied(f"robots.txt disallows {url}")
        try:
            raw = fetcher.get(url)
            members = read_members(raw)
        except (FetchError, ArchiveError) as exc:
            if failed is None or not _one_file_only(exc):
                raise
            first = first or exc
            failed.append({"year": year, "error": f"{type(exc).__name__}: {exc}"})
            if stored:
                done.append({"year": year, "sha256": stored, "state": "kept"})
            continue
        path = save_raw(data_dir, raw, SOURCE_ID, url)
        done.append({"year": year, "sha256": path.stem, "state": "downloaded",
                     "members": ", ".join(sorted(members))})
    if first and not done:
        raise first
    return done

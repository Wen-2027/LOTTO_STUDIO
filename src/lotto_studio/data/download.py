"""Sequential, polite download of the yearly ZIPs linked from dataset 72921.

robots.txt comes first. A missing file (404/410) means no rules; a refusal or a
server error means stop (RFC 9309: unreachable robots.txt = disallow all).
"""
from __future__ import annotations

import hashlib
import json
import urllib.parse
from pathlib import Path

from .archive import read_members
from .fetch import CDN_HOST, USER_AGENT, AccessDenied, FetchError, Fetcher
from .robots import Robots, RobotsError
from .store import save_raw

SOURCE_ID = "tlc:72921-linked-zip"
MIN_INTERVAL = 5.0


def robots_rules(fetcher: Fetcher, url: str) -> Robots:
    parts = urllib.parse.urlsplit(url)
    try:
        raw = fetcher.get(f"{parts.scheme}://{parts.netloc}/robots.txt")
    except FetchError as exc:
        if exc.status not in (404, 410):
            raise
        raw = b""
    try:
        return Robots(raw, USER_AGENT)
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


def read_downloaded(data_dir: Path, sha256: str) -> bytes:
    """Return a ZIP only if this program downloaded exactly these bytes."""
    manifest = data_dir / "manifest.jsonl"
    lines = manifest.read_text("utf-8").splitlines() if manifest.exists() else []
    bound = any(e["sha256"] == sha256 and e["source_id"] == SOURCE_ID
                and e["origin"].startswith(f"https://{CDN_HOST}/")
                for e in (json.loads(line) for line in lines if line))
    if not bound:
        raise ValueError(f"no download record for sha256 {sha256}")
    raw = (data_dir / "raw" / f"{sha256}.bin").read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha256:
        raise ValueError("stored file does not match its recorded sha256")
    return raw


def download_years(
    fetcher: Fetcher, links: dict[str, str], data_dir: Path, refresh: frozenset[str]
) -> list[dict[str, str]]:
    """Fetch ``{year: url}`` in order. Stops at the first refusal or failure.

    Each ZIP is checked before it is saved, so a bad file never enters raw/.
    """
    if not links:
        raise ValueError("no links to download")
    # Every host is consulted before the first file of any host is requested.
    rules = {netloc: robots_rules(fetcher, url) for netloc, url in
             {urllib.parse.urlsplit(u).netloc: u for u in links.values()}.items()}
    have = known_origins(data_dir)
    done: list[dict[str, str]] = []
    for year, url in links.items():
        if url in have and year not in refresh:
            done.append({"year": year, "sha256": have[url], "state": "kept"})
            continue
        if not rules[urllib.parse.urlsplit(url).netloc].can_fetch(url):
            raise AccessDenied(f"robots.txt disallows {url}")
        raw = fetcher.get(url)
        members = read_members(raw)
        path = save_raw(data_dir, raw, SOURCE_ID, url)
        done.append({"year": year, "sha256": path.stem, "state": "downloaded",
                     "members": ", ".join(sorted(members))})
    return done

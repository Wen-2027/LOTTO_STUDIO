"""Sequential, polite download of the yearly ZIPs linked from dataset 72921.

robots.txt comes first. A missing file (404/410) means no rules; a refusal or a
server error means stop (RFC 9309: unreachable robots.txt = disallow all).
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.robotparser
from pathlib import Path

from .archive import read_members
from .fetch import USER_AGENT, AccessDenied, FetchError, Fetcher
from .store import save_raw

SOURCE_ID = "tlc:72921-linked-zip"
MIN_INTERVAL = 5.0


def robots_rules(fetcher: Fetcher, url: str) -> urllib.robotparser.RobotFileParser:
    parts = urllib.parse.urlsplit(url)
    rules = urllib.robotparser.RobotFileParser()
    try:
        text = fetcher.get(f"{parts.scheme}://{parts.netloc}/robots.txt").decode(
            "utf-8", "replace")
    except FetchError as exc:
        if exc.status not in (404, 410):
            raise
        text = ""
    rules.parse(text.splitlines())
    return rules


def known_origins(data_dir: Path) -> dict[str, str]:
    """``origin URL -> sha256`` of the latest snapshot that is still on disk."""
    manifest = data_dir / "manifest.jsonl"
    if not manifest.exists():
        return {}
    entries = [json.loads(line) for line in manifest.read_text("utf-8").splitlines() if line]
    return {e["origin"]: e["sha256"] for e in entries
            if (data_dir / "raw" / f"{e['sha256']}.bin").exists()}


def download_years(
    fetcher: Fetcher, links: dict[str, str], data_dir: Path, refresh: frozenset[str]
) -> list[dict[str, str]]:
    """Fetch ``{year: url}`` in order. Stops at the first refusal or failure.

    Each ZIP is checked before it is saved, so a bad file never enters raw/.
    """
    if not links:
        raise ValueError("no links to download")
    rules = robots_rules(fetcher, next(iter(links.values())))
    have = known_origins(data_dir)
    done: list[dict[str, str]] = []
    for year, url in links.items():
        if url in have and year not in refresh:
            done.append({"year": year, "sha256": have[url], "state": "kept"})
            continue
        if not rules.can_fetch(USER_AGENT, url):
            raise AccessDenied(f"robots.txt disallows {url}")
        raw = fetcher.get(url)
        members = read_members(raw)
        path = save_raw(data_dir, raw, SOURCE_ID, url)
        done.append({"year": year, "sha256": path.stem, "state": "downloaded",
                     "members": ", ".join(sorted(members))})
    return done

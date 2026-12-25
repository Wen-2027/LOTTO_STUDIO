"""robots.txt matching per RFC 9309 (the standard library ignores ``*`` and ``$``).

Longest matching pattern wins; Allow wins a tie. Anything that cannot be read
with certainty raises RobotsError, which means: fetch nothing. The non-standard
Crawl-delay is honoured and does not affect grouping.
"""
from __future__ import annotations

import math
import re
import urllib.parse

# Widespread non-standard fields that never widen access.
_IGNORED = frozenset({"sitemap", "host", "clean-param",
                      "request-rate", "visit-time", "noindex"})
_ESCAPE = re.compile(r"%([0-9A-Fa-f]{2})")
_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


class RobotsError(ValueError):
    """The file cannot be interpreted; treat the whole host as disallowed."""


def _normalise(text: str) -> str:
    """Same spelling for pattern and path: encode non-ASCII, unify escapes."""
    encoded = urllib.parse.quote(text, safe="!#$%&'()*+,/:;=?@[]-._~")

    def fix(match: re.Match[str]) -> str:
        char = chr(int(match[1], 16))
        return char if char in _UNRESERVED else f"%{match[1].upper()}"

    return _ESCAPE.sub(fix, encoded)


def _matches(pattern: str, path: str) -> bool:
    """Prefix match with ``*`` and a final ``$``; no backtracking."""
    anchored = pattern.endswith("$")
    first, *rest = (pattern[:-1] if anchored else pattern).split("*")
    if not path.startswith(first):
        return False
    at = len(first)
    if not rest:
        return not anchored or at == len(path)
    for part in rest[:-1]:
        found = path.find(part, at)
        if found < 0:
            return False
        at = found + len(part)
    last = rest[-1]
    if anchored:
        return path.endswith(last) and len(path) - len(last) >= at
    return path.find(last, at) >= 0


class Robots:
    def __init__(self, raw: bytes, agent: str) -> None:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise RobotsError("robots.txt is not UTF-8") from exc
        token = agent.split("/")[0].strip().lower()
        groups: list[tuple[set[str], list[tuple[bool, str]]]] = []
        collecting_agents = False
        delays: list[tuple[int, float]] = []  # (group index, seconds); -1: before any group
        for number, line in enumerate(text.splitlines(), 1):
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            key, colon, value = line.partition(":")
            key, value = key.strip().lower(), value.strip()
            if not colon:
                raise RobotsError(f"line {number} is not a field")
            if key == "user-agent":
                if not collecting_agents:
                    groups.append((set(), []))
                groups[-1][0].add(value.split("/")[0].strip().lower())
                collecting_agents = True
            elif key in ("allow", "disallow"):
                collecting_agents = False
                if not groups:
                    raise RobotsError(f"line {number}: rule before any user-agent")
                if not value:
                    continue
                if not value.startswith(("/", "*")) or "$" in value[:-1]:
                    raise RobotsError(f"line {number}: unsupported pattern")
                groups[-1][1].append((key == "allow", _normalise(value)))
            elif key == "crawl-delay":
                try:
                    seconds = float(value)
                except ValueError as exc:
                    raise RobotsError(f"line {number}: bad crawl-delay") from exc
                if not (math.isfinite(seconds) and seconds >= 0):
                    raise RobotsError(f"line {number}: bad crawl-delay")
                delays.append((len(groups) - 1, seconds))
            elif key not in _IGNORED:
                raise RobotsError(f"line {number}: unknown field {key!r}")
        chosen = ([i for i, g in enumerate(groups) if token in g[0]]
                  or [i for i, g in enumerate(groups) if "*" in g[0]])
        self.rules = [rule for i in chosen for rule in groups[i][1]]
        self.crawl_delay = max((s for i, s in delays if i < 0 or i in chosen), default=0.0)

    def can_fetch(self, url: str) -> bool:
        parts = urllib.parse.urlsplit(url)
        path = _normalise((parts.path or "/") + (f"?{parts.query}" if parts.query else ""))
        if path == "/robots.txt":
            return True
        hits = [(len(p), allow) for allow, p in self.rules if _matches(p, path)]
        return max(hits)[1] if hits else True  # (length, True) beats (length, False)

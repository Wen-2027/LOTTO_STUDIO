"""Source facts recorded in the data directory's manifest.jsonl (T-81, SPEC 8.4).

The health page and the attribution show them; a bundle carries them so that a
reader without the data directory shows the same. Records are not trusted.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from . import fetch, quality

INDEX_SOURCE = "data.gov.tw:72921:index"  # manifest id of the saved link list (data.update)
_UTC_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_SHA256 = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class SourceFact:
    source_id: str  # a yearly source of dataset 72921, or INDEX_SOURCE
    url: str  # only claimed for a file handed over by hand
    sha256: str
    time: str  # UTC; import time when handed over by hand, else retrieval time


def is_yearly(source_id: str) -> bool:
    return getattr(quality.SOURCES.get(source_id), "origin", "") == "tlc:72921"


def is_valid(fact: SourceFact) -> bool:
    if not all(isinstance(v, str) for v in (fact.source_id, fact.url, fact.sha256, fact.time)):
        return False
    yearly = is_yearly(fact.source_id)
    host = fetch.CDN_HOST if yearly else "data.gov.tw"
    return bool((yearly or fact.source_id == INDEX_SOURCE)
                and fact.url.startswith(f"https://{host}/") and len(fact.url) <= 300
                and fact.url.isprintable() and " " not in fact.url
                and _SHA256.fullmatch(fact.sha256) and _UTC_TIME.fullmatch(fact.time))


def read_facts(root: Path) -> tuple[tuple[SourceFact, ...], bool]:
    """(yearly files and the latest link list, whether something was skipped)."""
    try:
        lines = (root / "manifest.jsonl").read_bytes().split(b"\n")
    except FileNotFoundError:
        return (), False
    except OSError:
        return (), True
    files: dict[tuple[str, bool], SourceFact] = {}
    index, skipped = None, False
    for line in filter(bytes.strip, lines):
        try:  # line by line: a cut inside one character must not drop the other records
            entry = json.loads(line.decode("utf-8"))
            source_id, url = entry["source_id"], entry["origin"]
            digest, time = entry["sha256"], entry["retrieved_at"]
            yearly = is_yearly(source_id)
            if not yearly and source_id != INDEX_SOURCE:
                continue
            owner = yearly and quality.SOURCES[source_id].claimed_origin
            if "!" in url and url.partition("!")[0].isalnum():
                continue  # a file unpacked from a yearly ZIP, not a source file
            url = url.removeprefix("owner_supplied:") if owner else url
            fact = SourceFact(source_id, url, digest, time)
            if not is_valid(fact):
                raise ValueError("record not in the expected format")
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            skipped = True
            continue
        if yearly:
            files.setdefault((digest, owner), fact)
        elif index is None or time >= index.time:
            index = fact
    return (*files.values(), *(() if index is None else (index,))), skipped

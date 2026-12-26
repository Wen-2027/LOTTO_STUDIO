"""The acceptance report of `owner_pc.py run` (D-083): what may leave the Owner's PC.

The code repository is public, so nothing is taken from a program's output or an error
message. Every line is built here from a fixed list of fields, and each value must have
the exact form of its field: a result word, a small number, a time, a date, a commit or a
SHA-256. Anything else becomes "?", never a copy of what was found. Draw numbers, names,
paths, addresses and settings have no field.
"""
from __future__ import annotations

import re
import urllib.parse
from collections.abc import Mapping
from datetime import datetime

ISSUE = "https://github.com/Wen-2027/LOTTO_STUDIO/issues/new"
MAX_URL = 2000  # what Windows hands to a browser is cut at about 2080 characters
STEPS = {"check": "前置", "send": "傳送", "upgrade": "升級", "drill": "演練",
         "rollback": "回復", "publish": "發布", "collect": "收集", "fetch": "取回",
         "compare": "比對"}
RESULTS = {"ok": "通過", "skip": "略過", "fail": "失敗", "off": "未啟用"}
SERVICE = ("stopped", "unknown")  # only told when going back failed as well
RUNS = ("ok", "partial", "denied", "rate_limited", "wait_requested", "failed", "unreadable")
PROBLEMS = ("never_ran", "publish_failed", "stale_L", "stale_P",
            *(f"last_run_{word}" for word in RUNS),
            # the daily result page: src/lotto_studio/data/daily.py and bundle.SKIPPED
            *(f"daily_{word}" for word in (
                "stopped", "unreadable", "started", "failed", "not_updated",
                *(f"mismatch_{game}" for game in ("L", "P")),
                *(f"skipped_{game}_{why}" for game in ("L", "P")
                  for why in ("source", "unreadable", "size")))))
PASTE = "報告已在剪貼簿：請在這裡按 Ctrl+A、Ctrl+V 貼上，再按送出。"


def word(value: object, allowed: tuple[str, ...]) -> str:
    return next((known for known in allowed if value == known), "?")


def number(value: object, most: int = 0xFFFFFFFF) -> str:
    return str(value) if type(value) is int and 0 <= value <= most else "?"


def digest(value: object, size: int) -> str:
    return value if isinstance(value, str) and re.fullmatch(f"[0-9a-f]{{{size}}}", value) else "?"


def moment(value: object, form: str = "%Y-%m-%dT%H:%M:%SZ") -> str:
    """The value written anew from the time it means, so nothing can ride along."""
    try:
        return datetime.strptime(value, form).strftime(form) if value.isascii() else "?"
    except (AttributeError, TypeError, ValueError):
        return "?"


def _pairs(value: object, most: int) -> list[tuple[object, object]]:
    rows = value if isinstance(value, list) else []
    return [tuple(row) for row in rows[-most:] if isinstance(row, (list, tuple)) and len(row) == 2]


def text(facts: Mapping[str, object]) -> str:
    """The whole report. Short, so that it fits into the address of a new Issue."""
    def part(name: str) -> Mapping:
        value = facts.get(name)
        return value if isinstance(value, Mapping) else {}

    local, steps, games = "%Y-%m-%dT%H:%M:%S", part("steps"), part("games")
    lines = [f"結果 {word(facts.get('result'), ('OK', 'STOP'))} {number(facts.get('code'))}",
             f"時間 {moment(facts.get('at'))}",
             f"目標 {digest(facts.get('target'), 40)}",
             f"原版 {digest(facts.get('old'), 40)}",
             f"現版 {digest(facts.get('now'), 40)}",
             "步驟 " + " ".join(f"{label}={RESULTS.get(str(steps[name]), '?')}"
                              for name, label in STEPS.items() if name in steps)]
    if "service" in facts:
        lines.append(f"服務 {word(facts['service'], SERVICE)}")
    if "others" in facts:  # containers of other projects: how many gone, disturbed, added
        three = facts["others"] if isinstance(facts["others"], list) else []
        lines.append("容器 " + " ".join(
            f"{label}={number(three[i] if len(three) == 3 else None, 999)}"
            for i, label in enumerate(("消失", "異動", "新增"))))
    for game in ("L", "P"):
        if isinstance(games.get(game), Mapping):
            one = games[game]
            lines.append(f"{game} {number(one.get('rows'), 99999)} "
                         f"{moment(one.get('date'), '%Y-%m-%d')} {digest(one.get('sha256'), 64)}")
    if isinstance(facts.get("problems"), list):
        lines.append("問題 " + (" ".join(word(p, PROBLEMS) for p in facts["problems"][:8]) or "-"))
    lines += [f"更新 {moment(at)} {word(end, RUNS)}" for at, end in _pairs(facts.get("updates"), 4)]
    for name, label in (("monitor", "監看"), ("task", "備份工作")):
        if name in facts:
            found = _pairs([facts[name]], 1)
            lines.append(f"{label} " + (f"{moment(found[0][0], local)} {number(found[0][1])}"
                                        if found else "-"))
    if "backups" in facts:
        kept = _pairs(facts["backups"], 3)
        lines += [f"備份 {moment(at)} {word(end, ('ok', 'failed'))}" for at, end in kept] or ["備份 -"]
    return "\n".join(lines) + "\n"


def address(report: str, at: object) -> tuple[str, bool]:
    """The page of a new Issue, filled in but not sent; False: the report did not fit."""
    def link(body: str) -> str:
        return ISSUE + "?" + urllib.parse.urlencode(
            {"title": f"NAS 驗收報告 {moment(at)}", "body": body})

    whole = link(report)
    return (whole, True) if len(whole) <= MAX_URL else (link(PASTE), False)

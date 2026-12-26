"""Turn engine output into Chinese reasons and suggestions.

The engine reports free English text; known forms are translated here and anything
else is passed through unchanged, so no reason is ever hidden.
"""
from __future__ import annotations

import re
from typing import Sequence

from ..domain.models import Response
from .texts import PARAM_NAMES, USER_INPUT, condition_label

STATUS_NAMES = {
    "FEASIBLE": "已產生",
    "PARTIAL": "部分結果",
    "INFEASIBLE": "無解",
    "UNKNOWN": "未能判定",
    "DATA_UNAVAILABLE": "資料不足",
    "INVALID_REQUEST": "設定有誤",
}
_CATEGORY = {"odd": "奇數", "big": "大號", "hot": "熱號", "cold": "冷號",
             "missing": "遺漏號", "repeat": "上期重號"}
_FIXED = {
    "no combination passes the enabled conditions": "沒有任何組合能同時通過套用中的條件。",
    "exhaustive search found no solution": "已完整搜尋，找不到符合全部限制的注組。",
    "stopped by node_limit": "搜尋達到節點上限就停止。",
    "stopped by time_limit_ms": "達到時間上限，搜尋提前停止。",
    "stopped by node_limit; infeasibility not proven": "搜尋達到節點上限就停止，尚未證明無解。",
    "stopped by time_limit_ms; infeasibility not proven": "搜尋達到時間上限就停止，尚未證明無解。",
    "stopped by node_limit; smaller ticket counts not fully searched":
        "搜尋達到節點上限，較少注數的可能性尚未搜尋完。",
    "stopped by time_limit_ms; smaller ticket counts not fully searched":
        "搜尋達到時間上限，較少注數的可能性尚未搜尋完。",
    "fewer relaxation steps may also give this many tickets":
        "放寬步數可能不是最少：較少步數也許能得到同樣注數，但未在上限內確認。",
    "engine busy with another request": "系統正在處理其他請求，請稍後再試。",
    "another count is running": "系統正在計算另一份通過比例，請稍後再按一次。",
    "out of memory": "伺服器記憶體不足，這次沒有完成。",
    "verification failed": "產生的號碼未通過獨立複核，已全部捨棄。",
    "previous draw missing": "缺少上期號碼。",
    "every second-zone number is excluded": "第二區號碼全部被排除。",
    "H4 forbids the same included number in two tickets":
        "「每注都含」必選號與跨組零重疊（H4）衝突，最多 1 注。",
    "H6 forbids the same second-zone number in two tickets":
        "「每注都含」第二區必選號與第二區不重複（H6）衝突，最多 1 注。",
    "no period in the window has a value": "統計範圍內沒有任何期別有資料。",
}


def _param(cid: str, key: str) -> str:
    return PARAM_NAMES.get((cid, key), key)


def _translate_invalid(message: str) -> str | None:
    """Request-contract violations (also used for profile and record imports)."""
    if message.startswith("previous_draw"):
        return f"上期號碼（{USER_INPUT}）必須剛好 6 個且不重複。"
    if message.startswith("seed "):
        return "亂數種子必須是 0～4294967295 的整數，或留空。"
    if message.startswith("S13.cmax"):
        return f"{condition_label('S13')}的共現次數上限不可大於統計期數。"
    if message.startswith("S05.big"):
        return f"{condition_label('S05')}：請至少選 1 種大：小比例，且不可重複。"
    if message.startswith("S06.W must be 0"):
        return f"{condition_label('S06')}：統計期數必須是 0（完整歷史）或 10～5000。"
    if found := re.fullmatch(r"S06: hot_n \+ cold_n must be <= (\d+)", message):
        return f"{condition_label('S06')}：熱號與冷號名次合計不可超過 {found[1]}。"
    if found := re.fullmatch(r"(S\d\d): unknown params key", message):
        return (f"{condition_label(found[1])}：含有目前版本不支援的參數"
                "（可能是舊版設定，例如 S05 的 range、S06 的 h）。")
    if found := re.fullmatch(r"(S\d\d)\.(\w+?)(?:\.(?:lo|hi))? must be (.*)", message):
        return f"{condition_label(found[1])}：「{_param(found[1], found[2])}」的值不合法。（{message}）"
    if found := re.fullmatch(r"(S\d\d)\.(\w+): lo > hi", message):
        return f"{condition_label(found[1])}：「{_param(found[1], found[2])}」下限大於上限。"
    if message.startswith("conditions: unknown condition ID"):
        return "conditions 含有不認識的條件代號。"
    if found := re.fullmatch(r"(S\d\d): expected keys enabled, locked, params", message):
        return f"{condition_label(found[1])}：只接受 enabled、locked、params 三個欄位。"
    if message.startswith("relax_order"):
        return "放寬順序必須剛好列出 S02～S14 各一次。"
    if re.fullmatch(r"m must be .*", message):
        return f"注數超出可接受範圍。（{message}）"
    if message.startswith("mode must be"):
        return "模式必須是 auto_relax 或 strict。"
    if message.startswith("game must be"):
        return "彩種必須是 L 或 P。"
    if found := re.fullmatch(r"(\w+) must be a boolean", message):
        return f"{found[1]} 必須是 true 或 false。"
    return None


_CHOSEN = (
    (r"one ticket holds at most (\d+) of the included numbers, (\d+) tickets hold (\d+)",
     "符合條件的組合一注最多含 {0} 個必選號，{1} 注最多含 {2} 個。"),
    (r"only (\d+) numbers are not excluded, a ticket needs 6",
     "排除後只剩 {0} 個號碼，一注需要 6 個。"),
    (r"(\d+) included numbers, one ticket holds 6", "必選 {0} 個號碼，「每注都含」時一注最多 6 個。"),
    (r"(\d+) included second-zone numbers, one ticket holds 1",
     "第二區必選 {0} 個，「每注都含」時只能 1 個。"),
    (r"(\d+) included numbers, (\d+) tickets hold (\d+)",
     "必選 {0} 個號碼，{1} 注最多容納 {2} 個。"),
    (r"(\d+) included second-zone numbers for (\d+) tickets", "第二區必選 {0} 個，但只有 {1} 注。"),
    (r"no combination that passes holds included number (\d+)",
     "必選號 {0} 不在任何符合條件的組合中。"),
    (r"a number cannot be both included and excluded", "同一號碼不能同時必選與排除。"),
)


def translate(message: str) -> str:
    for pattern, text in _CHOSEN:
        if found := re.fullmatch(pattern, message):
            return text.format(*found.groups())
    if found := re.fullmatch(
            r"(S\d\d) (non-)?(\w+): (\d+) tickets need (\d+) numbers, "
            r"included numbers leave room for (\d+)", message):
        kind = ("非" if found[2] else "") + _CATEGORY.get(found[3], found[3])
        return (f"{condition_label(found[1])}：{found[4]} 注合計至少需要 {found[5]} 個{kind}，"
                f"扣掉必選號後最多只能放 {found[6]} 個。")
    if found := re.fullmatch(r"(S\d\d): previous draw missing.*", message):
        return (f"{condition_label(found[1])}需要上一期號碼，目前沒有。"
                f"可輸入上期第一區 6 個號碼（{USER_INPUT}）。")
    if found := re.fullmatch(r"(S\d\d|hot/cold): needs (\d+) periods of history, got (\d+)", message):
        name = "熱號／冷號" if found[1] == "hot/cold" else condition_label(found[1])
        none = "（尚無通過品質檢查的資料）" if int(found[3]) == 0 else ""
        return f"{name}需要至少 {found[2]} 期歷史資料，目前只有 {found[3]} 期{none}。"
    if found := re.fullmatch(r"needs (\d+) periods of history, got (\d+)", message):
        return f"需要至少 {found[1]} 期歷史資料，目前只有 {found[2]} 期。"
    if found := re.fullmatch(r"(H4|H6) allows at most (\d+) .*requested (\d+)", message):
        rule = "跨組零重疊（H4）" if found[1] == "H4" else "第二區跨組不重複（H6）"
        return f"開啟{rule}時最多 {found[2]} 注，要求 {found[3]} 注。"
    if found := re.fullmatch(
            r"(S\d\d) (non-)?(\w+): (\d+) tickets need (\d+) numbers, only (\d+) exist", message):
        kind = ("非" if found[2] else "") + _CATEGORY.get(found[3], found[3])
        return (f"{condition_label(found[1])}：{found[4]} 注合計至少需要 {found[5]} 個{kind}，"
                f"但只有 {found[6]} 個。")
    if found := re.fullmatch(r"S03: smallest total (\d+) exceeds m\*hi=(\d+)", message):
        return (f"{condition_label('S03')}：互不重疊的號碼總和最少 {found[1]}，"
                f"超過各注上限合計 {found[2]}。")
    if found := re.fullmatch(r"S03: largest total (\d+) is below m\*lo=(\d+)", message):
        return (f"{condition_label('S03')}：互不重疊的號碼總和最多 {found[1]}，"
                f"低於各注下限合計 {found[2]}。")
    if found := re.fullmatch(r"never_seen: \[([0-9, ]*)\]", message):
        return f"歷史資料中從未出現的號碼：{found[1]}。"
    if message in _FIXED:
        return _FIXED[message]
    return _translate_invalid(message) or message


def _cause(cause: str) -> str:
    if found := re.fullmatch(r"infeasible by proof (\d) \((.*)\)", cause):
        return f"要求的注數已證明無解（證明 {found[1]}）：{translate(found[2])}"
    return translate(cause)


def time_limited(response: Response) -> bool:
    """A partial or missing result that the time limit (or a busy engine) caused."""
    return (response.status.value in ("PARTIAL", "UNKNOWN")
            and response.diagnostics.limit_hit == "time_limit_ms"
            # a proven maximum is not something a quieter server could improve
            and not (response.shortfall_reason or "").endswith("; proven maximum")
            and "verification failed" not in response.diagnostics.messages)


def counting_time_limited(messages: Sequence[str]) -> bool:
    return bool({"stopped by time_limit_ms", "another count is running"} & set(messages))


def shortfall(reason: str) -> tuple[list[str], str]:
    """Split a PARTIAL reason into (causes, whether the count is a proven maximum)."""
    found = re.fullmatch(r"(.*); returned \d+ of \d+ tickets; (proven|not proven) maximum", reason)
    if not found:
        return [reason], ""
    verdict = ("已證明這是上限，無法給出更多注。" if found[2] == "proven"
               else "未證明已是上限，可能還有更多注的解沒有找到。")
    return [_cause(c) for c in found[1].split("; ")], verdict


def suggestions(response: Response) -> list[str]:
    """What the user can adjust when no tickets could be returned."""
    status = response.status.value
    if status == "DATA_UNAVAILABLE":
        return ["解除該條件的鎖定（缺資料時會改為暫停該條件並照常選號），或停用它。",
                "需要上期號碼的條件（S01、S14）：也可以輸入上期號碼。"]
    if status == "INVALID_REQUEST":
        return ["依上面的原因修改設定後再產生一次。"]
    if status == "UNKNOWN":
        return ["減少注數，或放寬、關閉部分條件後再試。", "換一個亂數種子或稍後再試。",
                "「未能判定」不代表無解，自動放寬在此情況不會放寬任何條件。"]
    proof = response.diagnostics.proof
    by_proof = {
        1: ["放寬、解除鎖定或關閉部分軟性條件；有必選號或排除號時，也可減少它們。"],
        2: ["減少注數、必選號或排除號，或關閉跨組零重疊（H4）／第二區跨組不重複（H6）。"],
        3: ["減少注數、降低該條件要求的個數，或關閉跨組零重疊（H4）。"],
        4: ["調整和值範圍、減少注數，或關閉跨組零重疊（H4）。"],
        5: ["減少注數、放寬部分條件，或關閉跨組零重疊（H4）。"],
    }
    return by_proof.get(proof, ["放寬部分條件或減少注數。"])


def relax_reason(reason: str) -> tuple[str, str]:
    """'widened: infeasible by proof 4 (...)' -> (action, explanation) in Chinese."""
    found = re.fullmatch(r"(widened|disabled): infeasible by proof (\d) \((.*)\)", reason)
    if not found:
        return reason, ""
    action = "放寬" if found[1] == "widened" else "步數用盡，停用"
    return action, f"前一次嘗試無解（證明 {found[2]}）：{translate(found[3])}"

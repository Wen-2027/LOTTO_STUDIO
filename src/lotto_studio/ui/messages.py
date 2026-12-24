"""Turn an engine response into Chinese reasons and suggestions.

The engine reports free English text; known forms are translated here and anything
else is passed through unchanged, so no reason is ever hidden.
"""
from __future__ import annotations

import re

from ..domain.models import Response
from .texts import USER_INPUT, condition_label

STATUS_NAMES = {
    "FEASIBLE": "已產生",
    "INFEASIBLE": "無解",
    "UNKNOWN": "未能判定",
    "DATA_UNAVAILABLE": "資料不足",
    "INVALID_REQUEST": "設定有誤",
}
_CATEGORY = {"odd": "奇數", "big": "大號", "hot": "熱號", "cold": "冷號",
             "missing": "遺漏號", "repeat": "上期重號"}


def translate(message: str) -> str:
    if found := re.fullmatch(r"(S\d\d): previous draw missing.*", message):
        return (f"{condition_label(found[1])}需要上一期號碼，目前沒有。"
                f"請輸入上期第一區 6 個號碼（{USER_INPUT}），或關閉這個條件。")
    if found := re.fullmatch(r"(S\d\d): needs (\d+) periods of history, got (\d+)", message):
        return (f"{condition_label(found[1])}需要至少 {found[2]} 期歷史資料，"
                f"目前只有 {found[3]} 期（尚無通過品質檢查的資料）。")
    if found := re.fullmatch(r"(H4|H6) allows at most (\d+) .*requested (\d+)", message):
        rule = "跨組零重疊（H4）" if found[1] == "H4" else "第二區跨組不重複（H6）"
        return f"開啟{rule}時最多 {found[2]} 注，目前要求 {found[3]} 注。"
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
    fixed = {
        "no combination passes the enabled conditions": "沒有任何組合能同時通過已啟用的條件。",
        "exhaustive search found no solution": "已完整搜尋，找不到符合全部限制的注組。",
        "stopped by node_limit; infeasibility not proven": "搜尋達到次數上限就停止，尚未證明無解。",
        "stopped by time_limit_ms; infeasibility not proven": "搜尋達到時間上限就停止，尚未證明無解。",
        "engine busy with another request": "系統正在處理其他請求，請稍後再試。",
        "another count is running": "系統正在計算另一份通過比例，請稍後再按一次。",
        "stopped by time_limit_ms": "計算超過時間上限，沒有完成。",
        "out of memory": "伺服器記憶體不足，這次沒有完成。",
        "verification failed": "產生的號碼未通過獨立複核，已全部捨棄。",
    }
    if message in fixed:
        return fixed[message]
    if message.startswith("previous_draw"):
        return f"上期號碼（{USER_INPUT}）必須剛好 6 個且不重複。（{message}）"
    if message.startswith("seed "):
        return "亂數種子必須是 0～4294967295 的整數，或留空。"
    if message.startswith("S13.cmax"):
        return f"{condition_label('S13')}的共現次數上限不可大於統計期數。"
    return message


def suggestions(response: Response) -> list[str]:
    """What the user can adjust for a non-FEASIBLE response."""
    status = response.status.value
    if status == "DATA_UNAVAILABLE":
        return ["需要上期號碼的條件（S01、S14）：輸入上期號碼，或關閉該條件。",
                "需要歷史資料的條件（S06、S07、S13）：目前只能關閉。"]
    if status == "INVALID_REQUEST":
        return ["依上面的原因修改設定後再產生一次。"]
    if status == "UNKNOWN":
        return ["減少注數，或放寬、關閉部分條件後再試。", "換一個亂數種子或稍後再試。",
                "「未能判定」不代表無解，自動放寬模式在此情況不會放寬任何條件。"]
    proof = response.diagnostics.proof
    by_proof = {
        1: ["放寬或關閉部分軟性條件。"],
        2: ["減少注數，或關閉跨組零重疊（H4）／第二區跨組不重複（H6）。"],
        3: ["減少注數、降低該條件要求的個數，或關閉跨組零重疊（H4）。"],
        4: ["調整和值範圍、減少注數，或關閉跨組零重疊（H4）。"],
        5: ["減少注數、放寬部分條件，或關閉跨組零重疊（H4）。"],
    }
    return by_proof.get(proof, ["放寬部分條件或減少注數。"])


def relax_reason(reason: str) -> str:
    """'widened: infeasible by proof 4 (...)' -> Chinese."""
    found = re.fullmatch(r"(widened|disabled): infeasible by proof (\d) \((.*)\)", reason)
    if not found:
        return reason
    action = "放寬" if found[1] == "widened" else "步數用盡，停用"
    return f"{action}。前一次嘗試無解（證明 {found[2]}）：{translate(found[3])}"

"""Pass ratios of the enabled conditions, computed only when the user asks.

Results are cached in this session under the exact settings that produced them,
so a changed setting never shows an old ratio. The cache holds counts only,
never the user's records.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

import streamlit as st

from ..domain.models import PassCounts
from ..engine import count_passes
from . import local_data
from .local_data import LocalData
from .messages import STATUS_NAMES, counting_time_limited, translate
from .pages import research_enabled
from .results import suspended_table
from .texts import BUSY_NOTE, GAME_NAMES, LOADING, condition_label

MAX_CACHED = 20


def format_ratio(count: int, total: int) -> str:
    """Never rounds a partial share to 0% or 100%."""
    if count in (0, total):
        return "0%" if count == 0 else "100%"
    percent = count * 100 / total
    if percent < 0.01:
        return "< 0.01%"
    if percent > 99.99:
        return "> 99.99%"
    return f"{percent:.2f}%"


def _payload(game: str, conditions: Mapping[str, Any],
             previous: Mapping[str, Any] | None) -> dict[str, Any]:
    # m is required by the request contract but plays no part in counting
    return {"game": game, "m": 1, "conditions": dict(conditions), "previous_draw": previous}


def _show(game: str, result: PassCounts, s01_enabled: bool, loading: bool) -> None:
    if result.error is not None:
        status = result.error.value
        reasons = [translate(m) for m in result.messages] or ["引擎未提供原因。"]
        name = STATUS_NAMES[status]
        if loading and status == "DATA_UNAVAILABLE":  # T-246: not lacking, still on its way
            name, reasons = LOADING, ["鎖定的條件需要的資料尚未取得，載入完成後再計算一次。"]
        st.error(f"通過比例｜{name}\n"
                 + "\n".join(f"- {r}" for r in reasons))
        if counting_time_limited(result.messages):
            st.info(BUSY_NOTE)
        return
    total, joint = result.total_count, result.joint_count
    assert total is not None and joint is not None  # guaranteed when error is None
    rows = [{"條件": condition_label(cid), "通過組合數": f"{count:,}",
             "比例": format_ratio(count, total)}
            for cid, count in result.pass_count_by_condition.items()]
    rows.append({"條件": "全部同時通過", "通過組合數": f"{joint:,}",
                 "比例": format_ratio(joint, total)})
    st.table(rows, hide_index=True)
    st.caption("必選號與排除號（含排除尾數）：各條件列只算該條件本身，兩者都**不套用**。"
               "「全部同時通過」列**套用**排除號；必選號只在「每注都含」時套用，"
               "「整組至少一次」時**不套用**。第二區的必選與排除不影響本表，比例的分母一律是全部組合。")
    if research_enabled():
        st.caption("本表**不含研究排除**（下一期的研究排除不計入任何比例）。")
    suspended_table(result.suspended, loading)
    st.caption(f"{GAME_NAMES[game]}第一區全部組合共 {total:,} 組。比例只反映條件的鬆緊，"
               "與中獎機率無關。" + ("S01 只調整抽樣權重、不排除組合，因此不列入。" if s01_enabled else ""))


def render(game: str, conditions: Mapping[str, Any], previous: Mapping[str, Any] | None,
           data: LocalData | None = None, chosen: Mapping[str, Any] | None = None) -> None:
    payload = {**_payload(game, conditions, previous), **(chosen or {})}
    key = json.dumps(payload, sort_keys=True)
    # the key holds the hash only, never the draws; remote._drop drops keys
    # that do not end with the JSON's "}"
    if data is not None:
        payload["history"] = list(data.history)
        key += data.history_hash
    cache: dict[str, PassCounts] = st.session_state.setdefault("pass_cache", {})
    if st.button("計算通過比例", help="逐一檢查全部組合，大樂透可能需要十幾秒。"):
        cached = cache.get(key)
        if cached is None or cached.error is not None:  # failures can be retried
            with st.spinner("計算通過比例中……"):
                result = count_passes(payload)
            cache.pop(key, None)
            cache[key] = result
            while len(cache) > MAX_CACHED:
                del cache[next(iter(cache))]
    if (result := cache.get(key)) is not None:
        _show(game, result, bool(conditions["S01"]["enabled"]),
              data is None and local_data.loading())

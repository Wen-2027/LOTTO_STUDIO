"""Layout of the official yearly files: the single source for member names and columns.

Confirmed on the real official files (T-70 dispatch); engineering holds no copy
(D-044), so tests use made-up rows with these headers.
"""
from __future__ import annotations

DATE_FORMAT = "%Y/%m/%d"
_COMMON = {"period": "期別", "draw_date": "開獎日期", **{f"m{i}": f"獎號{i}" for i in range(1, 7)}}
# game -> (glob of the member inside a yearly ZIP, canonical column -> source column)
LAYOUT: dict[str, tuple[str, dict[str, str]]] = {
    "L": ("*大樂透_*.csv", _COMMON | {"extra": "特別號"}),
    "P": ("*威力彩_*.csv", _COMMON | {"extra": "第二區"}),
}

"""Chart specifications (Vega-Lite, drawn by Streamlit itself). No data is computed here.

Colours: the categorical order and the one-hue ramp are the validated dark palette; every
cell also carries its meaning as text, so nothing depends on telling two hues apart.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

import streamlit as st

SURFACE = "#0d1117"      # theme.backgroundColor
EMPTY = "#1c2430"        # a cell with nothing to report
INK, INK_SOFT, INK_DARK = "#f2f5fa", "#aeb9c9", "#000000"
GRID = "#2a3444"
SERIES = ("#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263")
RAMP = ("#0e3d7e", "#0f4a96", "#1757ac", "#1b64be", "#2370cd", "#257de0", "#338ced", "#519ced",
        "#6aabf1", "#84b9f3", "#9dc8f7", "#b6d5f8", "#cce3fd")  # low -> high on dark
_WHITE_INK_STEPS = 5     # ramp steps from here on need dark ink
BOARD_COLUMNS = 10
# T-244: 14px, the small print of a phone. A cell is about 30px wide at 360px: a note wider
# than four digits ("10次" fits) keeps the smaller size instead of running into the next one
_CELL_FONT, _LONG_NOTE_FONT, _NOTE_ROOM = 14, 11, 4
_BOTTOM = 20               # Streamlit always takes this much of the height as bottom padding
_CONFIG = {"background": "transparent", "view": {"stroke": None},
           "axis": {"labelColor": INK_SOFT, "titleColor": INK_SOFT, "gridColor": GRID,
                    "domainColor": GRID, "tickColor": GRID, "labelFontSize": 12,
                    "titleFontSize": 12}}


def ramp(value: float, low: float, high: float) -> tuple[str, str]:
    """(fill, ink) on the one-hue scale; a flat range takes the middle step."""
    share = 0.5 if high <= low else (value - low) / (high - low)
    step = round(share * (len(RAMP) - 1))
    return RAMP[step], INK if step < _WHITE_INK_STEPS else INK_DARK


def _note_size(note: str) -> int:
    wide = sum(2 if ord(c) > 0x2E7F else 1 for c in note)  # a CJK character counts twice
    return _CELL_FONT if wide <= _NOTE_ROOM else _LONG_NOTE_FONT


def board(cells: Mapping[int, Mapping[str, Any]], tooltip: Sequence[str], alt: str) -> None:
    """Numbers 1..n in rows of ten; a cell has `fill`, `ink`, `note` and tooltip fields."""
    rows = [{**cell, "number": f"{x:02d}", "column": (x - 1) % BOARD_COLUMNS,
             "row": (x - 1) // BOARD_COLUMNS, "size": _note_size(cell["note"])}
            for x, cell in cells.items()]
    height = 40 * (1 + max(r["row"] for r in rows)) + _BOTTOM

    def text(field: str, offset: int, weight: str, **size: Any) -> dict[str, Any]:
        return {"mark": {"type": "text", "dy": offset, "fontSize": _CELL_FONT,
                         "fontWeight": weight},
                "encoding": {"text": {"field": field}, "color": {
                    "field": "ink", "type": "nominal", "scale": None}, **size}}

    st.vega_lite_chart({
        "description": alt, "height": height, "padding": 0, "data": {"values": rows},
        "config": _CONFIG,
        "encoding": {"x": {"field": "column", "type": "ordinal", "axis": None,
                           "scale": {"paddingInner": 0.06, "paddingOuter": 0}},
                     "y": {"field": "row", "type": "ordinal", "axis": None,
                           "scale": {"paddingInner": 0.06, "paddingOuter": 0}},
                     "tooltip": [{"field": name, "title": name} for name in tooltip]},
        "layer": [{"mark": {"type": "rect", "cornerRadius": 4},
                   "encoding": {"color": {"field": "fill", "type": "nominal", "scale": None}}},
                  text("number", -8, "bold"),
                  text("note", 9, "normal",
                       size={"field": "size", "type": "quantitative", "scale": None})],
    }, width="stretch", theme=None)


def heat(counts: Mapping[int, int | None], label: str, unit: str, missing: str, alt: str) -> None:
    """Board coloured by one count per number; None is shown as `missing`, never as 0."""
    known = [c for c in counts.values() if c is not None]
    low, high = min(known, default=0), max(known, default=0)
    cells = {}
    for x, count in counts.items():
        fill, ink = (EMPTY, INK_SOFT) if count is None else ramp(count, low, high)
        note = missing if count is None else f"{count:,}"
        cells[x] = {"fill": fill, "ink": ink, "note": note, "號碼": f"{x:02d}",
                    label: note if count is None else f"{note} {unit}"}
    board(cells, ("號碼", label), alt)
    if known:
        st.caption(f"格內是{label}（{unit}）。顏色只表示本圖內的相對高低：由暗到亮＝由少到多"
                   f"（本圖 {low:,}～{high:,}），不能跨圖或跨期間比較。")


def bars(names: Sequence[str], values: Sequence[float], x: str, y: str, alt: str, *,
         expected: float | None = None, height: int = 200) -> None:
    """One series, one hue; short charts are labelled directly, long ones by tooltip."""
    rows = [{x: name, y: value} for name, value in zip(names, values)]
    few = len(rows) <= 8
    base = {"x": {"field": x, "type": "ordinal", "sort": None,
                  "axis": {"labelAngle": 0, "labelOverlap": True, "title": x}},
            "y": {"field": y, "type": "quantitative",
                  "axis": {"title": y, "tickCount": 4, "format": ",d"}},
            "tooltip": [{"field": x}, {"field": y, "format": ","}]}
    layer: list[dict[str, Any]] = [
        {"mark": {"type": "bar", "color": SERIES[0], "cornerRadiusEnd": 4 if few else 2,
                  **({"size": 28} if few else {})}, "encoding": base}]
    if few:
        layer.append({"mark": {"type": "text", "dy": -8, "color": INK, "fontSize": 12},
                      "encoding": {**base, "text": {"field": y, "format": ","}}})
    if expected is not None:
        layer.append({"mark": {"type": "rule", "color": INK, "strokeDash": [4, 4]},
                      "encoding": {"y": {"datum": expected}}})
    st.vega_lite_chart({"description": alt, "height": height, "data": {"values": rows},
                        "config": _CONFIG, "layer": layer}, width="stretch", theme=None)


def paired_bars(names: Sequence[str], groups: Mapping[str, Sequence[float]], x: str, y: str,
                alt: str, *, counts: Mapping[str, int]) -> None:
    """Two or three series side by side, in the fixed colour order, with a legend.

    `counts` (what the chart covers) is written as its title and into every data row, so
    the downloads Streamlit offers for a chart (picture, data table) carry it too.
    """
    rows = [{x: name, "系列": group, y: value, **counts} for group, values in groups.items()
            for name, value in zip(names, values)]
    st.vega_lite_chart({
        "description": alt, "height": 240, "data": {"values": rows}, "config": _CONFIG,
        "title": {"text": "、".join(f"{k} {v:,}" for k, v in counts.items()),
                  "color": INK, "fontSize": 12, "anchor": "start"},
        "mark": {"type": "bar", "cornerRadiusEnd": 3},
        "encoding": {
            "x": {"field": x, "type": "ordinal", "sort": None, "axis": {"labelAngle": 0},
                  "scale": {"paddingInner": 0.25}},
            "xOffset": {"field": "系列", "sort": None, "scale": {"paddingInner": 0.1}},
            "y": {"field": y, "type": "quantitative", "axis": {"tickCount": 4, "format": ",d"}},
            "color": {"field": "系列", "type": "nominal", "sort": None,
                      "scale": {"domain": list(groups), "range": list(SERIES[:len(groups)])},
                      "legend": {"title": None, "orient": "top", "labelColor": INK,
                                 "labelFontSize": 12}},
            "tooltip": [{"field": x}, {"field": "系列"}, {"field": y, "format": ",.2f"}]},
    }, width="stretch", theme=None)

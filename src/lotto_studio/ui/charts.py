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
_CONFIG = {"background": "transparent", "view": {"stroke": None},
           "axis": {"labelColor": INK_SOFT, "titleColor": INK_SOFT, "gridColor": GRID,
                    "domainColor": GRID, "tickColor": GRID, "labelFontSize": 12,
                    "titleFontSize": 12}}


def ramp(value: float, low: float, high: float) -> tuple[str, str]:
    """(fill, ink) on the one-hue scale; a flat range takes the middle step."""
    share = 0.5 if high <= low else (value - low) / (high - low)
    step = round(share * (len(RAMP) - 1))
    return RAMP[step], INK if step < _WHITE_INK_STEPS else INK_DARK


def board(cells: Mapping[int, Mapping[str, Any]], tooltip: Sequence[str], alt: str) -> None:
    """Numbers 1..n in rows of ten; a cell has `fill`, `ink`, `note` and tooltip fields."""
    rows = [{**cell, "number": f"{x:02d}", "column": (x - 1) % BOARD_COLUMNS,
             "row": (x - 1) // BOARD_COLUMNS} for x, cell in cells.items()]
    height = 46 * (1 + max(r["row"] for r in rows))

    def text(field: str, offset: int, size: int, weight: str) -> dict[str, Any]:
        return {"mark": {"type": "text", "dy": offset, "fontSize": size, "fontWeight": weight},
                "encoding": {"text": {"field": field}, "color": {
                    "field": "ink", "type": "nominal", "scale": None}}}

    st.vega_lite_chart({
        "description": alt, "height": height, "data": {"values": rows}, "config": _CONFIG,
        "encoding": {"x": {"field": "column", "type": "ordinal", "axis": None,
                           "scale": {"paddingInner": 0.06, "paddingOuter": 0}},
                     "y": {"field": "row", "type": "ordinal", "axis": None,
                           "scale": {"paddingInner": 0.06, "paddingOuter": 0}},
                     "tooltip": [{"field": name, "title": name} for name in tooltip]},
        "layer": [{"mark": {"type": "rect", "cornerRadius": 4},
                   "encoding": {"color": {"field": "fill", "type": "nominal", "scale": None}}},
                  text("number", -8, 13, "bold"), text("note", 9, 11, "normal")],
    }, width="stretch", theme=None)

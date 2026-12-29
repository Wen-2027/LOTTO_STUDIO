"""伺服器端設定防護：上傳上限與使用統計。"""
from __future__ import annotations

import inspect
import sys
import tomllib
import unittest
from pathlib import Path

from streamlit import config as st_config

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.ui import charts  # noqa: E402

Rgb = tuple[float, ...]


def rgb(colour: str) -> Rgb:
    return tuple(int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))


def luminance(colour: Rgb) -> float:
    red, green, blue = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
                        for c in colour)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(a: Rgb, b: Rgb) -> float:
    low, high = sorted((luminance(a), luminance(b)))
    return (high + 0.05) / (low + 0.05)


class ServerConfigTest(unittest.TestCase):
    def test_config_file_limits_upload_and_telemetry(self) -> None:
        data = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
        self.assertEqual(data["server"]["maxUploadSize"], 1)
        self.assertIs(data["browser"]["gatherUsageStats"], False)

    def test_built_in_exports_are_off(self) -> None:
        """T-193 (SPEC 8.4): Streamlit's own table and chart downloads carry no attribution.
        What the browser then shows needs a browser; this keeps the supported option."""
        data = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text("utf-8"))
        self.assertIs(data["client"]["disableDataExport"], True)
        self.assertIn("client.disableDataExport", st_config.get_config_options())

    def test_theme_is_dark_and_small_print_is_readable(self) -> None:
        """st.caption is the text colour at 60 % opacity (measured in Streamlit 1.69);
        WCAG AA asks 4.5:1, here on the page and on the lighter widget surface."""
        theme = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text("utf-8"))["theme"]
        self.assertEqual(theme["base"], "dark")
        self.assertFalse({"light", "dark"} & set(theme))  # one theme: nothing else to check
        self.assertEqual(theme["backgroundColor"], charts.SURFACE)
        self.assertEqual(theme["textColor"], charts.INK)
        text = rgb(theme["textColor"])
        for surface in ("backgroundColor", "secondaryBackgroundColor"):
            ground = rgb(theme[surface])
            small = tuple(0.6 * t + 0.4 * g for t, g in zip(text, ground))
            self.assertGreaterEqual(contrast(small, ground), 4.5, surface)
        self.assertGreaterEqual(contrast(rgb(theme["primaryColor"]),
                                         rgb(theme["backgroundColor"])), 4.5)

    def test_chart_text_is_readable_on_every_fill(self) -> None:
        self.assertGreaterEqual(contrast(rgb(charts.INK_SOFT), rgb(charts.EMPTY)), 4.5)
        for fill in charts.SERIES:
            self.assertGreaterEqual(contrast(rgb(charts.INK_DARK), rgb(fill)), 4.5, fill)
        steps = [charts.ramp(i, 0, len(charts.RAMP) - 1) for i in range(len(charts.RAMP))]
        self.assertEqual([fill for fill, _ in steps], list(charts.RAMP))
        for fill, ink in steps:
            self.assertGreaterEqual(contrast(rgb(ink), rgb(fill)), 4.49, fill)
        light = [luminance(rgb(fill)) for fill in charts.RAMP]
        self.assertEqual(light, sorted(light))  # one direction: brighter means more

    def test_heat_map_says_its_colours_are_relative(self) -> None:
        """Static: without draws no heat map is drawn, so the caption is read from source."""
        source = inspect.getsource(charts.heat)
        self.assertIn("顏色只表示本圖內的相對高低", source)
        self.assertIn("不能跨圖或跨期間比較", source)

    def test_option_names_are_known_to_streamlit(self) -> None:
        options = st_config.get_config_options()
        self.assertIn("theme.baseFontSize", options)
        self.assertIn("server.maxUploadSize", options)
        self.assertIn("browser.gatherUsageStats", options)


if __name__ == "__main__":
    unittest.main()

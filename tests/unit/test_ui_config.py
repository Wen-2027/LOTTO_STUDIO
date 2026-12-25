"""伺服器端設定防護：上傳上限與使用統計。"""
from __future__ import annotations

import tomllib
import unittest
from pathlib import Path

from streamlit import config as st_config

ROOT = Path(__file__).resolve().parents[2]


class ServerConfigTest(unittest.TestCase):
    def test_config_file_limits_upload_and_telemetry(self) -> None:
        data = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
        self.assertEqual(data["server"]["maxUploadSize"], 1)
        self.assertIs(data["browser"]["gatherUsageStats"], False)

    def test_small_print_is_readable_on_the_light_theme(self) -> None:
        """st.caption is the text colour at 60 % opacity (measured in Streamlit 1.69) on
        white; WCAG AA asks 4.5:1. The dark theme is left alone: it measures 6.1:1."""
        theme = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text("utf-8"))["theme"]
        self.assertEqual(set(theme), {"light"})  # anything else would reach the dark theme
        self.assertEqual(set(theme["light"]), {"textColor"})
        text = theme["light"]["textColor"].removeprefix("#")
        shown = [0.6 * int(text[i:i + 2], 16) / 255 + 0.4 for i in (0, 2, 4)]
        linear = [((c + 0.055) / 1.055) ** 2.4 for c in shown]  # all above 0.04
        luminance = 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
        self.assertGreaterEqual(1.05 / (luminance + 0.05), 4.5)

    def test_option_names_are_known_to_streamlit(self) -> None:
        options = st_config.get_config_options()
        self.assertIn("theme.light.textColor", options)
        self.assertIn("server.maxUploadSize", options)
        self.assertIn("browser.gatherUsageStats", options)


if __name__ == "__main__":
    unittest.main()

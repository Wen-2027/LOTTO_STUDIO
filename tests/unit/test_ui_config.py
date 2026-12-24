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

    def test_option_names_are_known_to_streamlit(self) -> None:
        options = st_config.get_config_options()
        self.assertIn("server.maxUploadSize", options)
        self.assertIn("browser.gatherUsageStats", options)


if __name__ == "__main__":
    unittest.main()

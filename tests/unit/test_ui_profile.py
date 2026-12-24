"""Personal settings file: round trip, strict validation, applying it to the widgets."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.domain import CONDITION_IDS, DEFAULT_RELAX_ORDER  # noqa: E402
from lotto_studio.ui import profile_view  # noqa: E402
from lotto_studio.ui.profile import (MAX_BYTES, ProfileError, build_profile,  # noqa: E402
                                     parse_profile)

ORDER = ["S03", *(c for c in DEFAULT_RELAX_ORDER if c != "S03")]


def sample(**extra: object) -> dict:
    data = {"schema": "lotto-studio/profile", "version": 1, "game": "P", "mode": "strict", "m": 3,
            "h4_disjoint": False, "h6_second_disjoint": True, "relax_order": ORDER,
            "conditions": {
                "S01": {"enabled": True, "locked": True,
                        "params": {"r": 3, "beta": 1.5, "beta_prev": 2.0}},
                "S05": {"enabled": True, "locked": False, "params": {"tau": 20, "big": [1, 3]}},
                "S06": {"enabled": True, "locked": False,
                        "params": {"W": 321, "hot_n": 4, "cold_n": 5}},
                "S09": {"enabled": False, "locked": False, "params": {"M": 4}},
            }}
    data.update(extra)
    return data


def encode(data: object) -> bytes:
    return json.dumps(data).encode()


class ProfileFileTest(unittest.TestCase):
    def test_round_trip(self) -> None:
        request = parse_profile(encode(sample()))
        conditions = {c: request.conditions[c].to_dict() for c in CONDITION_IDS}
        text = build_profile("P", request.mode, request.m, request.h4_disjoint,
                             request.h6_second_disjoint, conditions, request.relax_order)
        again = parse_profile(text.encode())
        self.assertEqual(again, request)
        self.assertEqual(set(json.loads(text)), set(sample()))

    def test_rejected_files(self) -> None:
        cases = {
            "not json": b"{",
            "not utf-8": b"\xff\xfe\x00",
            "deep": b"[" * 50_000,
            "too big": encode(sample()) + b" " * MAX_BYTES,
            "duplicate key": b'{"m": 1, "m": 2}',
            "other schema": encode(sample(schema="x")),
            "bool version": encode(sample(version=True)),
            "unknown key": encode(sample(history=[])),
            "records key": encode(sample(records=[])),
            "seed key": encode(sample(seed=1)),
            "missing key": encode({k: v for k, v in sample().items() if k != "m"}),
            "bad mode": encode(sample(mode="loose")),
            "bool m": encode(sample(m=True)),
            "over cap": encode(sample(m=9)),
            "unknown condition": encode(sample(conditions={"S99": {}})),
            "unknown param": encode(sample(conditions={"S02": {"params": {"x": 1}}})),
            "old S05": encode(sample(conditions={"S05": {"params": {"range": [1, 6]}}})),
            "nan": encode(sample(conditions={"S01": {"params": {"beta": float("nan")}}})),
            "short order": encode(sample(relax_order=ORDER[:-1])),
        }
        for name, data in cases.items():
            with self.subTest(name=name), self.assertRaises(ProfileError):
                parse_profile(data)

    def test_applied_settings_reach_the_widgets(self) -> None:
        state: dict = {}
        with mock.patch.object(profile_view, "st", SimpleNamespace(session_state=state)):
            profile_view.apply(parse_profile(encode(sample())))
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()
        for key, value in state.items():
            app.session_state[key] = value
        app.run()
        self.assertEqual([e.value for e in app.exception], [])
        self.assertEqual(app.radio(key="w_game").value, "P")
        self.assertEqual(app.radio(key="w_mode").value, "strict")
        self.assertEqual(app.number_input(key="w_m").value, 3)
        self.assertFalse(app.toggle(key="w_h4").value)
        self.assertTrue(app.checkbox(key="w_P_S01_locked").value)
        self.assertEqual(app.slider(key="w_P_S01_beta_prev").value, 2.0)
        self.assertEqual(app.session_state["w_P_S05_big"], [1, 3])
        self.assertEqual(app.selectbox(key="w_P_S06_Wsel").value, -1)
        self.assertEqual(app.number_input(key="w_P_S06_Wcustom").value, 321)
        self.assertFalse(app.toggle(key="w_P_S09_enabled").value)
        self.assertEqual(app.number_input(key="w_P_S09_M").value, 4)
        self.assertEqual(app.session_state["relax_order"], ORDER)


if __name__ == "__main__":
    unittest.main()

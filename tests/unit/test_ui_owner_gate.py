"""Owner gate (T-75): default deny. Addresses and settings are MADE UP."""
from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from streamlit import config as st_config
from streamlit.auth_util import is_authlib_installed
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.ui import owner_gate  # noqa: E402

OWNER = "owner@example.test"
SECRETS = {"auth": {"redirect_uri": "http://localhost:8501/oauth2callback"},
           "owner": {"emails": [OWNER]}}
USER = {"is_logged_in": True, "email_verified": True, "email": OWNER,
        "iat": int(time.time())}
NOW = 1_000_000_000  # a fixed clock for the age tests


def script() -> None:
    import streamlit as st

    from lotto_studio.ui import owner_gate

    if owner_gate.panel():
        st.write("REMOTE")
    st.write("PUBLIC")


def run(user: dict, secrets: dict = SECRETS) -> AppTest:
    app = AppTest.from_function(script, default_timeout=60)
    app.user = dict(user)
    for key, value in secrets.items():
        app.secrets[key] = value
    return app.run()


class DecisionTest(unittest.TestCase):
    def test_only_the_verified_listed_owner(self) -> None:
        self.assertEqual(owner_gate.denial(USER, SECRETS, {}), "")
        self.assertEqual(owner_gate.denial(USER | {"email": OWNER.upper()}, SECRETS, {}), "")

    def test_not_logged_in(self) -> None:
        for flag in (None, False, "true", 1):
            with self.subTest(flag=flag):
                self.assertEqual(
                    owner_gate.denial(USER | {"is_logged_in": flag}, SECRETS, {}),
                    owner_gate.NOT_LOGGED_IN)
        self.assertEqual(owner_gate.denial({}, SECRETS, {}), owner_gate.NOT_LOGGED_IN)

    def test_unverified_email(self) -> None:
        for flag in (None, False, "true", 1):
            with self.subTest(flag=flag):
                self.assertEqual(
                    owner_gate.denial(USER | {"email_verified": flag}, SECRETS, {}),
                    owner_gate.UNVERIFIED)

    def test_wrong_email(self) -> None:
        for email in (None, "", "other@example.test", "owner@example.tes", OWNER + " ",
                      "x" + OWNER, ["owner@example.test"], "\uff4fwner@example.test"):
            with self.subTest(email=email):
                self.assertEqual(owner_gate.denial(USER | {"email": email}, SECRETS, {}),
                                 owner_gate.NOT_OWNER)

    def test_login_at_most_twelve_hours_old(self) -> None:
        def decide(iat: object, now: float = NOW) -> str:
            return owner_gate.denial(USER | {"iat": iat}, SECRETS, {}, now=now)

        self.assertEqual(owner_gate.MAX_LOGIN_AGE, 12 * 60 * 60)
        oldest, newest = NOW - owner_gate.MAX_LOGIN_AGE, NOW + owner_gate.CLOCK_SKEW
        for iat in (NOW, float(NOW), oldest, newest):
            with self.subTest(iat=iat):
                self.assertEqual(decide(iat), "")
        for iat in (oldest - 1, newest + 1, None, str(NOW), [NOW], 0, -NOW, 10**400,
                    float("nan"), float("inf"), float("-inf")):
            with self.subTest(iat=iat):
                self.assertEqual(decide(iat), owner_gate.STALE_LOGIN)
        for iat in (True, False):  # numbers in range here, so only the type refuses them
            with self.subTest(iat=iat):
                self.assertEqual(decide(iat, now=1), owner_gate.STALE_LOGIN)
        without = {k: v for k, v in USER.items() if k != "iat"}
        self.assertEqual(owner_gate.denial(without, SECRETS, {}), owner_gate.STALE_LOGIN)

    def test_missing_or_malformed_settings(self) -> None:
        auth, owner = SECRETS["auth"], SECRETS["owner"]
        for secrets in ({}, {"auth": auth}, {"owner": owner}, {"auth": {}, "owner": owner},
                        {"auth": "on", "owner": owner}, {"auth": auth, "owner": {}},
                        {"auth": auth, "owner": {"emails": []}},
                        {"auth": auth, "owner": {"emails": OWNER}},
                        {"auth": auth, "owner": {"emails": [""]}},
                        {"auth": auth, "owner": {"emails": [OWNER, 1]}}, None):
            with self.subTest(secrets=secrets):
                self.assertEqual(owner_gate.denial(USER, secrets, {}),
                                 owner_gate.NOT_CONFIGURED)

    def test_trusted_headers_could_forge_the_user_so_deny(self) -> None:
        self.assertEqual(owner_gate.denial(USER, SECRETS, {"X-Email": "email"}),
                         owner_gate.NOT_CONFIGURED)


class PageTest(unittest.TestCase):
    def shown(self, app: AppTest) -> list[str]:
        self.assertFalse(app.exception)
        return [m.value for m in app.markdown]

    def test_owner_sees_remote_data(self) -> None:
        app = run(USER)
        self.assertEqual(self.shown(app), ["REMOTE", "PUBLIC"])
        self.assertEqual([b.label for b in app.button], ["登出"])
        self.assertIn("其他分頁", app.caption[0].value)  # these stay logged in
        self.assertEqual(len(app.info), 0)

    def test_logout_takes_effect_in_the_same_run(self) -> None:
        app = run(USER)
        with mock.patch("streamlit.logout") as logout:
            app.button(key="owner_logout").click().run()
        logout.assert_called_once_with()
        self.assertEqual(self.shown(app), ["PUBLIC"])

    def test_everyone_else_keeps_the_rest_of_the_app(self) -> None:
        cases = (
            ({"is_logged_in": False}, SECRETS, owner_gate.NOT_LOGGED_IN, "登入"),
            (USER | {"email": "other@example.test"}, SECRETS, owner_gate.NOT_OWNER, "登出"),
            (USER | {"email_verified": False}, SECRETS, owner_gate.UNVERIFIED, "登出"),
            (USER | {"iat": 0}, SECRETS, owner_gate.STALE_LOGIN, "登出"),
            (USER, {"unrelated": 1}, owner_gate.NOT_CONFIGURED, None),
        )
        for user, secrets, reason, label in cases:
            with self.subTest(reason=reason):
                app = run(user, secrets)
                self.assertEqual(self.shown(app), ["PUBLIC"])
                self.assertEqual([i.value for i in app.info], [reason])
                self.assertEqual([b.label for b in app.button], [label] if label else [])

    def test_header_setting_is_read_from_streamlit(self) -> None:
        old = st_config.get_option("server.trustedUserHeaders")
        self.addCleanup(st_config.set_option, "server.trustedUserHeaders", old)
        st_config.set_option("server.trustedUserHeaders", {"X-Email": "email"})
        self.assertEqual(self.shown(run(USER)), ["PUBLIC"])

    def test_login_button_uses_the_default_provider(self) -> None:
        app = run({"is_logged_in": False})
        with mock.patch("streamlit.login") as login:
            app.button(key="owner_login").click().run()
        login.assert_called_once_with()
        with mock.patch("streamlit.login", side_effect=RuntimeError("secret detail")):
            app.button(key="owner_login").click().run()
        self.assertEqual([e.value for e in app.error], [owner_gate.LOGIN_FAILED])

    def test_login_dependency_is_installed(self) -> None:
        self.assertTrue(is_authlib_installed())


if __name__ == "__main__":
    unittest.main()

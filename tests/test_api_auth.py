"""API sign-in tests. Run from the repo root: .venv/bin/python -m unittest discover tests"""
from __future__ import annotations

import unittest

from tests.support import TEST_PASSWORD, reset_tables  # noqa: I001  (sets up the test env first)

from api.main import app
from src.accounts import AUTH_COOKIE_NAME
from tests.asgi_client import Client


class AuthApiTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_tables("login_failures", "user_sessions", "body_metrics")
        self.client = Client(app)

    def login(self, username: str = "tester", password: str = TEST_PASSWORD):
        return self.client.post("/api/auth/login", {"username": username, "password": password})

    def test_login_sets_httponly_cookie_and_me_works(self) -> None:
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"username": "tester"})
        set_cookie = response.header_values("set-cookie")[0].lower()
        self.assertIn("httponly", set_cookie)
        self.assertIn("samesite=strict", set_cookie)
        self.assertNotIn("secure", set_cookie)  # plain http in this test
        self.assertEqual(self.client.get("/api/me").json(), {"username": "tester"})

    def test_cookie_is_secure_over_https(self) -> None:
        self.client.scheme = "https"
        set_cookie = self.login().header_values("set-cookie")[0].lower()
        self.assertIn("secure", set_cookie)

    def test_wrong_password_and_unknown_user_get_the_same_401(self) -> None:
        wrong = self.login(password="nope")
        unknown = self.login(username="nobody")
        self.assertEqual((wrong.status_code, unknown.status_code), (401, 401))
        self.assertEqual(wrong.json(), unknown.json())
        self.assertNotIn(AUTH_COOKIE_NAME, self.client.cookies)

    def test_lockout_after_five_failures(self) -> None:
        for _ in range(5):
            self.assertEqual(self.login(password="nope").status_code, 401)
        locked = self.login()  # even the right password is refused while locked
        self.assertEqual(locked.status_code, 429)
        self.assertTrue(locked.header_values("retry-after"))

    def test_logout_revokes_the_session(self) -> None:
        self.login()
        token = self.client.cookies[AUTH_COOKIE_NAME]
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 204)
        self.assertNotIn(AUTH_COOKIE_NAME, self.client.cookies)
        # Replaying the old token must not work either.
        self.client.cookies[AUTH_COOKIE_NAME] = token
        self.assertEqual(self.client.get("/api/me").status_code, 401)

    def test_protected_endpoints_need_a_session(self) -> None:
        self.assertEqual(self.client.get("/api/me").status_code, 401)
        self.assertEqual(self.client.get("/api/dashboard").status_code, 401)

    def test_a_stored_session_signs_in(self) -> None:
        # A session created outside a login request (e.g. by a script) is accepted too.
        from src.accounts import create_user_session

        self.client.cookies[AUTH_COOKIE_NAME] = create_user_session("tester")
        self.assertEqual(self.client.get("/api/me").json(), {"username": "tester"})


class AsUserTest(unittest.TestCase):
    def test_as_user_scopes_active_username(self) -> None:
        from src.accounts import as_user
        from src.accounts import active_username

        default = active_username()
        with as_user("tester"):
            self.assertEqual(active_username(), "tester")
        self.assertEqual(active_username(), default)


if __name__ == "__main__":
    unittest.main()

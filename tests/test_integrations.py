"""Signing in with Strava and FatSecret. Run: .venv/bin/python -m unittest discover -s tests -t ."""
from __future__ import annotations

import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from tests.support import TEST_PASSWORD, reset_tables  # noqa: I001  (sets up the test env first)

from api.main import app
from src.database import get_connection, get_user_credential
from tests.asgi_client import Client

APP_KEYS = {
    "STRAVA_CLIENT_ID": "123",
    "STRAVA_CLIENT_SECRET": "strava-secret",
    "FATSECRET_CONSUMER_KEY": "fs-key",
    "FATSECRET_CONSUMER_SECRET": "fs-secret",
    "PUBLIC_URL": "",
}


def location(response) -> tuple[str, dict]:
    url = urlsplit(response.header_values("location")[0])
    return f"{url.scheme}://{url.netloc}{url.path}" if url.netloc else url.path, {k: v[0] for k, v in parse_qs(url.query).items()}


def service_mode(client: Client) -> str:
    return next(s for s in client.get("/api/settings").json()["services"] if s["id"] == "strava")["connectMode"]


class IntegrationsTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_tables("user_credentials", "oauth_states")
        patcher = mock.patch.dict(os.environ, APP_KEYS)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = Client(app, scheme="https")
        self.assertEqual(self.client.post("/api/auth/login", {"username": "tester", "password": TEST_PASSWORD}).status_code, 200)
        # The service sends the browser back cross-site: the session cookie does not come along.
        self.returning = Client(app, scheme="https")

    def strava_state(self) -> str:
        response = self.client.get("/api/integrations/strava/connect")
        self.assertEqual(response.status_code, 303)
        url, params = location(response)
        self.assertEqual(url, "https://www.strava.com/oauth/authorize")
        self.assertEqual(params["redirect_uri"], "https://testserver/api/integrations/strava/callback")
        self.assertEqual((params["client_id"], params["scope"]), ("123", "read,activity:read_all"))
        return params["state"]

    def test_strava_connect_and_callback(self) -> None:
        state = self.strava_state()
        with mock.patch("src.strava.exchange_code_for_token", return_value={"refresh_token": "r-1", "access_token": "a"}) as exchange:
            back = self.returning.get(f"/api/integrations/strava/callback?state={state}&code=abc&scope=read,activity:read_all")
        exchange.assert_called_once_with("abc")
        self.assertEqual(location(back), ("/settings", {"connected": "strava"}))
        self.assertEqual(get_user_credential("strava", "refresh_token", username="tester"), "r-1")
        # A state works once.
        again = self.returning.get(f"/api/integrations/strava/callback?state={state}&code=abc&scope=read,activity:read_all")
        self.assertIn("expired", location(again)[1]["error"])

    def test_strava_callback_failures_save_nothing(self) -> None:
        cases = [
            (lambda: "forged", "&code=abc&scope=activity:read_all", "expired"),
            (self.strava_state, "&error=access_denied", "not granted"),
            (self.strava_state, "&code=abc&scope=read", "share your activities"),
        ]
        with mock.patch("src.strava.exchange_code_for_token") as exchange:
            for make_state, query, expected in cases:
                back = self.returning.get(f"/api/integrations/strava/callback?state={make_state()}{query}")
                self.assertIn(expected, location(back)[1]["error"])
        exchange.assert_not_called()
        self.assertIsNone(get_user_credential("strava", "refresh_token", username="tester"))

    def test_a_new_connect_replaces_the_pending_one(self) -> None:
        first = self.strava_state()
        self.strava_state()
        with mock.patch("src.strava.exchange_code_for_token") as exchange:
            back = self.returning.get(f"/api/integrations/strava/callback?state={first}&code=abc&scope=activity:read_all")
        self.assertIn("expired", location(back)[1]["error"])
        exchange.assert_not_called()

    def test_expired_state(self) -> None:
        state = self.strava_state()
        old = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        with get_connection() as conn:
            conn.execute("UPDATE oauth_states SET created_at = ?", (old,))
        with mock.patch("src.strava.exchange_code_for_token") as exchange:
            back = self.returning.get(f"/api/integrations/strava/callback?state={state}&code=abc&scope=activity:read_all")
        self.assertIn("expired", location(back)[1]["error"])
        exchange.assert_not_called()

    def test_connect_needs_a_session_and_app_keys(self) -> None:
        self.assertEqual(Client(app).get("/api/integrations/strava/connect").status_code, 401)
        with mock.patch.dict(os.environ, {"STRAVA_CLIENT_ID": ""}):
            url, params = location(self.client.get("/api/integrations/strava/connect"))
        self.assertEqual(url, "/settings")
        self.assertIn("not set up", params["error"])

    def paste_state(self) -> str:
        with mock.patch.dict(os.environ, {"STRAVA_CONNECT": "paste"}):
            _, params = location(self.client.get("/api/integrations/strava/connect"))
            self.assertEqual(params["redirect_uri"], "http://localhost/strava-connected")
            self.assertEqual(service_mode(self.client), "paste")
        return params["state"]

    def test_strava_paste_mode(self) -> None:
        self.assertEqual(service_mode(self.client), "redirect")
        state = self.paste_state()
        address = f"http://localhost/strava-connected?state={state}&code=abc&scope=read,activity:read_all"
        with mock.patch("src.strava.exchange_code_for_token", return_value={"refresh_token": "r-2"}) as exchange:
            response = self.client.post("/api/integrations/strava/paste", {"url": f"  {address}  "})
        self.assertEqual(response.status_code, 200, response.body)
        exchange.assert_called_once_with("abc")
        self.assertEqual(get_user_credential("strava", "refresh_token", username="tester"), "r-2")
        self.assertEqual(self.client.post("/api/integrations/strava/paste", {"url": address}).status_code, 400)  # used up

    def test_strava_paste_mode_rejects_bad_addresses(self) -> None:
        with mock.patch("src.strava.exchange_code_for_token") as exchange:
            self.assertEqual(self.client.post("/api/integrations/strava/paste", {"url": "abc"}).status_code, 422)
            denied = self.client.post("/api/integrations/strava/paste", {"url": f"http://localhost/x?state={self.paste_state()}&error=access_denied"})
            self.assertEqual((denied.status_code, denied.json()["detail"]), (400, "Strava access was not granted."))
            # Someone else's sign-in cannot be finished from this session.
            other = Client(app, scheme="https")
            other.post("/api/auth/login", {"username": "other", "password": TEST_PASSWORD})
            stolen = f"http://localhost/x?state={self.paste_state()}&code=abc&scope=activity:read_all"
            self.assertEqual(other.post("/api/integrations/strava/paste", {"url": stolen}).status_code, 400)
            self.assertEqual(Client(app).post("/api/integrations/strava/paste", {"url": stolen}).status_code, 401)
        exchange.assert_not_called()

    def fatsecret_state(self) -> str:
        with mock.patch("src.fatsecret.request_token", return_value={"oauth_token": "req", "oauth_token_secret": "req-secret"}) as request_token:
            response = self.client.get("/api/integrations/fatsecret/connect")
        self.assertEqual(location(response), ("https://authentication.fatsecret.com/oauth/authorize", {"oauth_token": "req"}))
        callback = urlsplit(request_token.call_args.kwargs["callback_url"])
        self.assertEqual(f"{callback.scheme}://{callback.netloc}{callback.path}", "https://testserver/api/integrations/fatsecret/callback")
        return parse_qs(callback.query)["state"][0]

    def test_fatsecret_connect_and_callback(self) -> None:
        exchanged = {"oauth_token": "acc", "oauth_token_secret": "acc-secret"}
        with mock.patch("src.fatsecret.exchange_verifier", return_value=exchanged) as exchange:
            wrong = self.returning.get(f"/api/integrations/fatsecret/callback?state={self.fatsecret_state()}&oauth_token=other&oauth_verifier=v")
            self.assertIn("not granted", location(wrong)[1]["error"])
            exchange.assert_not_called()
            back = self.returning.get(f"/api/integrations/fatsecret/callback?state={self.fatsecret_state()}&oauth_token=req&oauth_verifier=v")
        exchange.assert_called_once_with("req", "req-secret", "v")
        self.assertEqual(location(back), ("/settings", {"connected": "fatsecret"}))
        self.assertEqual(get_user_credential("fatsecret", "access_token", username="tester"), "acc")
        self.assertEqual(get_user_credential("fatsecret", "access_token_secret", username="tester"), "acc-secret")
        self.assertIsNone(get_user_credential("fatsecret", "access_token", username="other"))

if __name__ == "__main__":
    unittest.main()

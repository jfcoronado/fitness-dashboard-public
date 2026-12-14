"""Settings endpoint tests: keys, "Sync now" runs and the Shortcut token.
Run: .venv/bin/python -m unittest discover -s tests -t ."""
from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import requests

from tests.support import TEST_PASSWORD, reset_tables  # noqa: I001  (sets up the test env first)

from api.main import app
from src import syncs
from src.api_tokens import username_for_api_token
from src.accounts import active_username
from src.database import get_connection, get_user_credential
from tests.asgi_client import Client


def service(body: dict, service_id: str) -> dict:
    return next(s for s in body["services"] if s["id"] == service_id)


class SettingsTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_tables("user_credentials", "sync_runs", "api_tokens", "gym_sessions")
        self.client = Client(app)
        self.assertEqual(self.client.post("/api/auth/login", {"username": "tester", "password": TEST_PASSWORD}).status_code, 200)
        self.calls: list[str] = []

    def fake_hevy(self, run) -> None:
        """Replace Hevy's sync with `run` (ready once a key is stored, as the real one is)."""
        fake = syncs.Service("hevy", "Hevy", lambda: bool(get_user_credential("hevy", "api_key")), run)
        patcher = mock.patch.dict(syncs.SERVICES, {"hevy": fake})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_lists_every_service_disconnected(self) -> None:
        body = self.client.get("/api/settings").json()
        self.assertEqual([s["id"] for s in body["services"]], ["strava", "fatsecret", "hevy", "ultrahuman"])
        self.assertTrue(all(not s["connected"] and s["lastRun"] is None for s in body["services"]))
        self.assertEqual((service(body, "hevy")["connect"], service(body, "strava")["connect"]), ("key", "oauth"))
        self.assertEqual(body["appleHealth"]["tokens"], [])

    def test_save_and_remove_a_key(self) -> None:
        saved = self.client.put("/api/settings/hevy/key", {"value": "  abc123  "})
        self.assertEqual(saved.status_code, 200, saved.body)
        self.assertTrue(service(saved.json(), "hevy")["connected"])
        self.assertTrue(service(saved.json(), "hevy")["removable"])
        self.assertEqual(get_user_credential("hevy", "api_key", username="tester"), "abc123")
        self.assertIsNone(get_user_credential("hevy", "api_key", username="other"))
        self.assertNotIn("abc123", saved.body.decode())  # keys are never sent back

        removed = self.client.delete("/api/settings/hevy/key").json()
        self.assertFalse(service(removed, "hevy")["connected"])

    def test_key_validation(self) -> None:
        self.assertEqual(self.client.put("/api/settings/hevy/key", {"value": "   "}).status_code, 422)
        self.assertEqual(self.client.put("/api/settings/strava/key", {"value": "x"}).status_code, 400)
        self.assertEqual(self.client.put("/api/settings/nope/key", {"value": "x"}).status_code, 404)
        self.assertEqual(Client(app).put("/api/settings/hevy/key", {"value": "x"}).status_code, 401)

    def test_sync_now_runs_as_the_user_and_records_the_result(self) -> None:
        def run() -> int:
            self.calls.append(active_username())
            return 12

        self.fake_hevy(run)
        self.assertEqual(self.client.post("/api/settings/hevy/sync").status_code, 400)  # not connected yet
        self.client.put("/api/settings/hevy/key", {"value": "abc"})
        started = self.client.post("/api/settings/hevy/sync")
        self.assertEqual(started.status_code, 202, started.body)
        self.assertEqual(self.calls, ["tester"])
        last = service(self.client.get("/api/settings").json(), "hevy")["lastRun"]
        self.assertEqual((last["status"], last["rows"], last["error"]), ("ok", 12, None))
        self.assertEqual(last["lastSuccessAt"], last["finishedAt"])

    def test_a_failed_sync_keeps_its_error_and_the_last_success(self) -> None:
        self.fake_hevy(lambda: 3)
        self.client.put("/api/settings/hevy/key", {"value": "abc"})
        self.client.post("/api/settings/hevy/sync")

        def fail() -> int:
            response = requests.Response()
            response.status_code = 401
            raise requests.HTTPError(response=response)

        self.fake_hevy(fail)
        self.client.post("/api/settings/hevy/sync")
        last = service(self.client.get("/api/settings").json(), "hevy")["lastRun"]
        self.assertEqual(last["status"], "error")
        self.assertIn("rejected the credentials", last["error"])
        self.assertIsNotNone(last["lastSuccessAt"])

    def test_one_run_at_a_time_unless_the_old_one_is_stale(self) -> None:
        self.fake_hevy(lambda: 1)
        self.client.put("/api/settings/hevy/key", {"value": "abc"})
        self.assertIsNotNone(syncs.start_run("tester", "hevy"))
        self.assertEqual(self.client.post("/api/settings/hevy/sync").status_code, 409)
        self.assertIsNotNone(syncs.start_run("other", "hevy"))  # other users are not blocked

        old = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
        with get_connection() as conn:
            conn.execute("UPDATE sync_runs SET started_at = ? WHERE status = 'running'", (old,))
        self.assertEqual(self.client.post("/api/settings/hevy/sync").status_code, 202)

    def test_shortcut_token(self) -> None:
        first = self.client.post("/api/settings/apple-health/token")
        self.assertEqual(first.status_code, 201)
        token = first.json()["token"]
        self.assertEqual(username_for_api_token(token), "tester")
        self.assertEqual(len(self.client.get("/api/settings").json()["appleHealth"]["tokens"]), 1)

        second = self.client.post("/api/settings/apple-health/token").json()["token"]
        self.assertIsNone(username_for_api_token(token))  # rotating revokes the old one
        self.assertEqual(username_for_api_token(second), "tester")

        self.assertEqual(self.client.delete("/api/settings/apple-health/token").status_code, 204)
        self.assertIsNone(username_for_api_token(second))
        self.assertEqual(self.client.get("/api/settings").json()["appleHealth"]["tokens"], [])
        self.assertEqual(Client(app).post("/api/settings/apple-health/token").status_code, 401)


class DescribeErrorTest(unittest.TestCase):
    def test_messages(self) -> None:
        response = requests.Response()
        response.status_code = 429
        self.assertIn("Rate limit", syncs.describe_error(requests.HTTPError(response=response)))
        self.assertIn("Could not reach", syncs.describe_error(requests.ConnectionError()))
        self.assertEqual(syncs.describe_error(RuntimeError("Missing key")), "Missing key")


if __name__ == "__main__":
    unittest.main()

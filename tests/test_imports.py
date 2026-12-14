"""Importing export files from Settings. Run: .venv/bin/python -m unittest discover -s tests -t ."""
from __future__ import annotations

import json
import unittest

from tests.support import TEST_PASSWORD, reset_tables  # noqa: I001  (sets up the test env first)

from api.main import app
from src.database import get_connection
from tests.asgi_client import Client


class ImportsTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_tables("body_metrics", "ultrahuman_daily", "gym_sessions")
        self.client = Client(app)
        self.assertEqual(self.client.post("/api/auth/login", {"username": "tester", "password": TEST_PASSWORD}).status_code, 200)

    def upload(self, kind: str, filename: str, content: bytes, client: Client | None = None):
        return (client or self.client).post(f"/api/settings/import/{kind}?filename={filename}", raw_body=content)

    def rows(self, sql: str) -> list[tuple]:
        with get_connection() as conn:
            return [tuple(row) for row in conn.execute(sql)]

    def test_apple_health_csv(self) -> None:
        response = self.upload("apple_health", "export.csv", b"date,weight_lb,body_fat_pct\n2026-11-20,155.5,22\n2026-11-21,155,21.8\n")
        self.assertEqual(response.status_code, 200, response.body)
        self.assertEqual(response.json(), {"rows": 2})
        self.assertEqual(
            self.rows("SELECT username, date, weight_lb, source FROM body_metrics ORDER BY date"),
            [("tester", "2026-11-20", 155.5, "apple_health"), ("tester", "2026-11-21", 155.0, "apple_health")],
        )

    def test_garmin_json_and_ultrahuman_csv(self) -> None:
        garmin = json.dumps([{"date": "2026-11-20", "sleep score": 81, "resting heart rate": 52}]).encode()
        self.assertEqual(self.upload("garmin", "garmin.json", garmin).json(), {"rows": 1})
        self.assertEqual(self.upload("ultrahuman", "uh.CSV", b"date,hrv\n2026-11-21,48\n").json(), {"rows": 1})
        self.assertEqual(
            self.rows("SELECT username, date, sleep_score, resting_heart_rate, hrv_ms FROM ultrahuman_daily ORDER BY date"),
            [("tester", "2026-11-20", 81.0, 52.0, None), ("tester", "2026-11-21", None, None, 48.0)],
        )

    def test_gym_log_reimport_replaces_the_same_days(self) -> None:
        log = b"date,exercise,sets,reps,weight_lb\n2026-11-20,Squat,3,5,200\n"
        self.assertEqual(self.upload("gym", "gym.csv", log).json(), {"rows": 1})
        self.assertEqual(self.upload("gym", "gym.csv", log).json(), {"rows": 1})
        self.assertEqual(self.rows("SELECT username, exercise, source FROM gym_sessions"), [("tester", "Squat", "import")])

    def test_bad_files(self) -> None:
        self.assertEqual(self.upload("apple_health", "export.xml", b"<xml/>").status_code, 422)
        self.assertEqual(self.upload("apple_health", "export.csv", b"").status_code, 422)
        self.assertEqual(self.upload("nope", "export.csv", b"a\n1\n").status_code, 404)
        broken = self.upload("garmin", "garmin.json", b"{not json")
        self.assertEqual(broken.status_code, 400)
        self.assertIn("Could not import", broken.json()["detail"])
        self.assertEqual(self.upload("apple_health", "export.csv", b"date\n2026-11-20\n", client=Client(app)).status_code, 401)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM body_metrics"), [(0,)])


if __name__ == "__main__":
    unittest.main()

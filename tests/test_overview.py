"""Overview page endpoint tests. Run: .venv/bin/python -m unittest discover -s tests -t ."""
from __future__ import annotations

import unittest
from unittest import mock

import pandas as pd

from tests.support import TEST_PASSWORD, reset_tables  # noqa: I001  (sets up the test env first)

from api.main import app
from src.database import get_connection
from tests.asgi_client import Client

THIS_WEEK = pd.Timestamp("2026-11-23")  # a Monday


def chart(body: dict, chart_id: str) -> dict:
    return next(c for c in body["charts"] if c["id"] == chart_id)


class OverviewTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_tables("body_metrics", "ultrahuman_daily", "nutrition_daily", "strava_activities", "gym_sessions")
        self.client = Client(app)
        self.assertEqual(self.client.post("/api/auth/login", {"username": "tester", "password": TEST_PASSWORD}).status_code, 200)
        patcher = mock.patch("api.routes.overview.current_week_start", return_value=THIS_WEEK)
        patcher.start()
        self.addCleanup(patcher.stop)

    def get(self) -> dict:
        response = self.client.get("/api/overview")
        self.assertEqual(response.status_code, 200, response.body)
        return response.json()

    def test_empty(self) -> None:
        body = self.get()
        self.assertEqual((body["currentWeek"], body["firstWeek"]), ("2026-11-23", None))
        self.assertTrue(all(c["points"] == [] for c in body["charts"]))

    def test_weekly_series_share_one_timeline_up_to_this_week(self) -> None:
        with get_connection() as conn:
            conn.executemany(
                "INSERT INTO body_metrics (username, date, weight_lb, source) VALUES (?, ?, ?, 'apple_health')",
                [("tester", "2026-11-10", 156), ("tester", "2026-11-12", 154), ("other", "2026-10-01", 150)],
            )
            conn.execute("INSERT INTO strava_activities (username, strava_id, type, start_date, distance_km) VALUES ('tester', '1', 'Ride', '2026-11-17T08:00:00Z', 40)")
        body = self.get()
        self.assertEqual(body["firstWeek"], "2026-11-09")
        weight = chart(body, "weight")
        self.assertEqual([(p["date"], p["value"]) for p in weight["points"]], [("2026-11-09", 155.0), ("2026-11-16", None), ("2026-11-23", None)])
        self.assertEqual((weight["kind"], weight["goodWhen"], weight["goal"]), ("line", "down", 180.0))
        self.assertEqual([p["value"] for p in chart(body, "ride_km")["points"]], [0.0, 40.0, 0.0])
        self.assertEqual([p["value"] for p in chart(body, "run_km")["points"]], [0.0, 0.0, 0.0])

    def test_requires_sign_in(self) -> None:
        self.assertEqual(Client(app).get("/api/overview").status_code, 401)


if __name__ == "__main__":
    unittest.main()

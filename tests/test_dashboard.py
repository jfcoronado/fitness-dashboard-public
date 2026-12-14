"""Dashboard endpoint tests. Run: .venv/bin/python -m unittest discover -s tests -t ."""
from __future__ import annotations

import unittest
from unittest import mock

import pandas as pd

from tests.support import TEST_PASSWORD, reset_tables  # noqa: I001  (sets up the test env first)

from api.main import app
from src.database import get_connection
from tests.asgi_client import Client

THIS_WEEK = pd.Timestamp("2026-11-23")  # a Monday
LAST_WEEK = THIS_WEEK - pd.Timedelta(weeks=1)


def metric(body: dict, metric_id: str) -> dict:
    return next(m for s in body["sections"] for m in s["metrics"] if m["id"] == metric_id)


class DashboardTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_tables("body_metrics", "nutrition_daily", "strava_activities", "ultrahuman_daily", "gym_sessions", "planned_rides")
        self.client = Client(app)
        self.assertEqual(self.client.post("/api/auth/login", {"username": "tester", "password": TEST_PASSWORD}).status_code, 200)
        # Freeze "today" so the current week is predictable.
        for target, value in (
            ("api.routes.dashboard.current_week_start", THIS_WEEK),
            ("src.coach._today", THIS_WEEK + pd.Timedelta(days=2)),
        ):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def insert(self, sql: str, *rows: tuple) -> None:
        with get_connection() as conn:
            conn.executemany(sql, rows)

    def get(self, week: str | None = None) -> dict:
        response = self.client.get("/api/dashboard" + (f"?week={week}" if week else ""))
        self.assertEqual(response.status_code, 200, response.body)
        return response.json()

    def test_defaults_to_the_current_week_even_without_data(self) -> None:
        body = self.get()
        self.assertEqual((body["week"], body["currentWeek"], body["hasData"]), ("2026-11-23", "2026-11-23", False))
        self.assertEqual([w["value"] for w in body["weeks"]], ["2026-11-23"])
        self.assertIsNone(body["latestWeekWithData"])
        self.assertIsNone(body["coach"])
        self.assertIsNone(metric(body, "weight")["value"])

    def test_points_to_the_latest_week_with_data(self) -> None:
        self.insert("INSERT INTO body_metrics (username, date, weight_lb, source) VALUES (?, ?, ?, 'apple_health')", ("tester", "2026-09-02", 155))
        body = self.get()
        self.assertFalse(body["hasData"])
        self.assertEqual(body["latestWeekWithData"], "2026-08-31")
        self.assertEqual([w["value"] for w in body["weeks"]], ["2026-11-23", "2026-08-31"])
        # The goal uses the latest weigh-in up to the selected week, even an old one.
        self.assertEqual((body["goal"]["weight"], body["goal"]["date"]), (155.0, "2026-09-02"))

    def test_running_card_shows_only_with_runs_this_week_or_last(self) -> None:
        ids = lambda body: [m["id"] for s in body["sections"] for m in s["metrics"]]  # noqa: E731
        self.insert(
            "INSERT INTO strava_activities (username, strava_id, type, start_date, distance_km) VALUES (?, ?, ?, ?, ?)",
            ("tester", "1", "Ride", f"{THIS_WEEK:%Y-%m-%d}T08:00:00", 40.0),
        )
        self.assertNotIn("running_km", ids(self.get()))
        self.assertIn("cycling_km", ids(self.get()))
        self.insert(
            "INSERT INTO strava_activities (username, strava_id, type, start_date, distance_km) VALUES (?, ?, ?, ?, ?)",
            ("tester", "2", "Run", f"{LAST_WEEK:%Y-%m-%d}T08:00:00", 5.0),
        )
        body = self.get()
        self.assertEqual((metric(body, "running_km")["value"], metric(body, "running_km")["previous"]), (None, 5.0))

    def test_metrics_carry_the_previous_week(self) -> None:
        self.insert(
            "INSERT INTO body_metrics (username, date, weight_lb, source) VALUES (?, ?, ?, 'apple_health')",
            ("tester", f"{LAST_WEEK:%Y-%m-%d}", 152.0),
            ("tester", f"{THIS_WEEK + pd.Timedelta(days=2):%Y-%m-%d}", 150.5),
        )
        self.insert(
            "INSERT INTO strava_activities (username, strava_id, type, start_date, distance_km) VALUES (?, ?, 'Ride', ?, ?)",
            ("tester", "1", f"{LAST_WEEK:%Y-%m-%d}T08:00:00", 40.0),
            ("tester", "2", f"{THIS_WEEK:%Y-%m-%d}T08:00:00", 55.5),
        )
        body = self.get()
        self.assertTrue(body["hasData"])
        self.assertEqual({k: metric(body, "weight")[k] for k in ("value", "previous", "goodWhen")}, {"value": 150.5, "previous": 152.0, "goodWhen": "down"})
        self.assertEqual((metric(body, "cycling_km")["value"], metric(body, "cycling_km")["previous"]), (55.5, 40.0))
        self.assertEqual(body["charts"]["rideKm"][-2:], [{"label": "Nov 16", "value": 40.0}, {"label": "Nov 23", "value": 55.5}])
        self.assertIn("You rode 55.5 km.", body["coach"]["facts"])

    def test_coach_leaves_out_missing_facts(self) -> None:
        self.insert(
            "INSERT INTO strava_activities (username, strava_id, type, start_date, distance_km) VALUES (?, ?, 'Ride', ?, ?)",
            ("tester", "1", f"{THIS_WEEK:%Y-%m-%d}T08:00:00", 20.0),
        )
        coach = self.get()["coach"]
        self.assertEqual(coach["label"], "This week")
        self.assertEqual(coach["facts"], ["You rode 20.0 km."])
        self.assertTrue(coach["recommendations"])
        self.assertFalse(any("no data" in text for text in coach["facts"] + coach["recommendations"]))

    def test_other_users_data_is_not_shown(self) -> None:
        self.insert("INSERT INTO body_metrics (username, date, weight_lb, source) VALUES (?, ?, ?, 'apple_health')", ("other", "2026-11-24", 150))
        body = self.get()
        self.assertFalse(body["hasData"])
        self.assertIsNone(body["goal"]["weight"])

    def test_bad_or_unknown_weeks(self) -> None:
        self.assertEqual(self.client.get("/api/dashboard?week=not-a-date").status_code, 422)
        self.assertEqual(self.client.get("/api/dashboard?week=2026-01-05").status_code, 404)
        self.assertEqual(self.client.get("/api/dashboard?week=2026-11-23").status_code, 200)


if __name__ == "__main__":
    unittest.main()

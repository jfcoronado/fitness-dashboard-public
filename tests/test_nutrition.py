"""Nutrition page endpoint tests. Run: .venv/bin/python -m unittest discover -s tests -t ."""
from __future__ import annotations

import unittest
from unittest import mock
from zoneinfo import ZoneInfo

import pandas as pd

from tests.support import TEST_PASSWORD, reset_tables  # noqa: I001  (sets up the test env first)

from api.main import app
from src.database import get_connection
from tests.asgi_client import Client

THIS_WEEK = pd.Timestamp("2026-11-23")  # a Monday


def metric(body: dict, metric_id: str) -> dict:
    return next(m for m in body["metrics"] if m["id"] == metric_id)


class NutritionTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_tables("nutrition_daily", "strava_activities")
        self.client = Client(app)
        self.assertEqual(self.client.post("/api/auth/login", {"username": "tester", "password": TEST_PASSWORD}).status_code, 200)
        for target, value in (
            ("api.routes.nutrition.current_week_start", THIS_WEEK),
            ("api.routes.nutrition.local_timezone", ZoneInfo("America/Mexico_City")),
        ):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def log(self, *rows: tuple) -> None:
        """Rows of (username, date, calories, protein, carbs, fat)."""
        with get_connection() as conn:
            conn.executemany(
                "INSERT INTO nutrition_daily (username, date, calories_consumed, protein_g, carbs_g, fat_g) VALUES (?, ?, ?, ?, ?, ?)", rows
            )

    def get(self, week: str | None = None) -> dict:
        response = self.client.get("/api/nutrition" + (f"?week={week}" if week else ""))
        self.assertEqual(response.status_code, 200, response.body)
        return response.json()

    def test_empty(self) -> None:
        body = self.get()
        self.assertFalse(body["hasData"])
        self.assertEqual(len(body["days"]), 7)
        self.assertTrue(all(d["calories"] is None and d["target"] == [2150, 2250] for d in body["days"]))
        self.assertIsNone(metric(body, "days_logged")["value"])
        self.assertEqual(body["missing"], ["Fiber", "Sugar", "Sodium"])

    def test_averages_cover_logged_days_only(self) -> None:
        self.log(
            ("tester", "2026-11-17", 2500, 150, 250, 80),
            ("tester", "2026-11-23", 2000, 190, 200, 70),
            ("tester", "2026-11-25", 2400, 170, 260, 90),
            ("other", "2026-11-24", 5000, 10, 10, 10),
        )
        body = self.get()
        self.assertTrue(body["hasData"])
        self.assertEqual((metric(body, "calories")["value"], metric(body, "calories")["previous"]), (2200.0, 2500.0))
        self.assertEqual(metric(body, "protein")["value"], 180.0)
        self.assertEqual(metric(body, "protein_days")["value"], 1.0)
        self.assertEqual(metric(body, "days_logged")["value"], 2.0)
        self.assertEqual([d["calories"] for d in body["days"]], [2000.0, None, 2400.0, None, None, None, None])
        calories = next(s for s in body["series"] if s["id"] == "calories_consumed")
        self.assertEqual([p["date"] for p in calories["points"]], ["2026-11-17", "2026-11-23", "2026-11-25"])

    def test_long_ride_days_get_the_higher_target_in_local_time(self) -> None:
        with get_connection() as conn:
            conn.executemany(
                "INSERT INTO strava_activities (username, strava_id, type, start_date, moving_time_min) VALUES (?, ?, ?, ?, ?)",
                [
                    # 02:00 UTC on Wednesday is still Tuesday evening in Mexico City.
                    ("tester", "1", "Ride", "2026-11-26T02:00:00Z", 150),
                    ("tester", "2", "Ride", "2026-11-28T14:00:00Z", 45),  # short
                    ("tester", "3", "Run", "2026-11-29T14:00:00Z", 150),  # not a ride
                    ("other", "4", "Ride", "2026-11-27T14:00:00Z", 200),
                ],
            )
        days = self.get()["days"]
        self.assertEqual([d["date"] for d in days if d["longRide"]], ["2026-11-25"])
        self.assertEqual(next(d for d in days if d["longRide"])["target"], [2600, 2800])

    def test_bad_weeks_and_sign_in(self) -> None:
        self.assertEqual(self.client.get("/api/nutrition?week=nope").status_code, 422)
        self.assertEqual(self.client.get("/api/nutrition?week=2026-01-05").status_code, 404)
        self.assertEqual(Client(app).get("/api/nutrition").status_code, 401)


if __name__ == "__main__":
    unittest.main()

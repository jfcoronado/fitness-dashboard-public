"""Cardio page and planned-ride endpoint tests. Run: .venv/bin/python -m unittest discover -s tests -t ."""
from __future__ import annotations

import datetime as dt
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

import pandas as pd

from tests.support import TEST_PASSWORD, reset_tables  # noqa: I001  (sets up the test env first)

from api.main import app
from src.database import get_connection
from tests.asgi_client import Client

THIS_WEEK = pd.Timestamp("2026-11-23")  # a Monday
TODAY = dt.date(2026, 11, 25)


def metric(body: dict, metric_id: str) -> dict:
    return next(m for m in body["metrics"] if m["id"] == metric_id)


def weekly(body: dict, chart_id: str) -> list[dict]:
    return next(c for c in body["weekly"] if c["id"] == chart_id)["points"]


class CardioTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_tables("strava_activities", "body_metrics", "planned_rides")
        self.client = Client(app)
        self.assertEqual(self.client.post("/api/auth/login", {"username": "tester", "password": TEST_PASSWORD}).status_code, 200)
        for target, value in (
            ("api.routes.cardio.current_week_start", THIS_WEEK),
            ("api.routes.cardio._today", TODAY),
            ("api.routes.cardio.local_timezone", ZoneInfo("America/Mexico_City")),
        ):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def activity(self, *rows: tuple) -> None:
        """Rows of (username, id, type, start, km, minutes, avg speed, watts, heart rate)."""
        with get_connection() as conn:
            conn.executemany(
                "INSERT INTO strava_activities (username, strava_id, type, start_date, distance_km, moving_time_min, average_speed_kmh, average_watts, average_heartrate) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )

    def get(self, week: str | None = None) -> dict:
        response = self.client.get("/api/cardio" + (f"?week={week}" if week else ""))
        self.assertEqual(response.status_code, 200, response.body)
        return response.json()

    def test_empty(self) -> None:
        body = self.get()
        self.assertFalse(body["hasData"])
        self.assertIsNone(metric(body, "ride_km")["value"])
        self.assertEqual(body["activities"], [])
        self.assertEqual(weekly(body, "ride_km"), [])
        self.assertEqual(body["weightVsRides"], [])

    def test_week_totals_and_weighted_averages(self) -> None:
        self.activity(
            ("tester", "1", "Ride", "2026-11-17T08:00:00Z", 30.0, 60.0, 30.0, 150.0, 140.0),
            ("tester", "2", "Ride", "2026-11-24T08:00:00Z", 60.0, 120.0, 30.0, 200.0, 150.0),
            ("tester", "3", "VirtualRide", "2026-11-26T08:00:00Z", 10.0, 60.0, 10.0, 100.0, 120.0),
            ("tester", "4", "Run", "2026-11-25T07:00:00Z", 5.0, 30.0, 10.0, None, 160.0),
            ("other", "5", "Ride", "2026-11-25T07:00:00Z", 99.0, 60.0, 99.0, 300.0, 100.0),
        )
        body = self.get()
        self.assertTrue(body["hasData"])
        self.assertEqual((metric(body, "ride_km")["value"], metric(body, "ride_km")["previous"]), (70.0, 30.0))
        self.assertEqual(metric(body, "ride_hours")["value"], 3.0)
        self.assertEqual(metric(body, "ride_speed")["value"], 23.33)  # 70 km in 3 h, not the mean of 30 and 10
        self.assertEqual(metric(body, "ride_watts")["value"], 166.67)  # weighted by time
        self.assertEqual(metric(body, "run_km")["value"], 5.0)
        self.assertEqual([a["id"] for a in body["activities"]], ["3", "4", "2"])  # newest first, only this week
        self.assertEqual(body["activities"][0]["start"], "2026-11-26T02:00")  # Mexico City time
        self.assertEqual(weekly(body, "ride_km"), [{"date": "2026-11-16", "value": 30.0}, {"date": "2026-11-23", "value": 70.0}])
        self.assertEqual(weekly(body, "run_km"), [{"date": "2026-11-16", "value": 0.0}, {"date": "2026-11-23", "value": 5.0}])

    def test_run_card_only_with_recent_runs(self) -> None:
        self.activity(
            ("tester", "1", "Run", "2026-08-25T07:00:00Z", 5.0, 30.0, 10.0, None, None),
            ("tester", "2", "Ride", "2026-11-24T08:00:00Z", 60.0, 120.0, 30.0, 200.0, None),
        )
        body = self.get()
        self.assertNotIn("run_km", [m["id"] for m in body["metrics"]])  # no runs this week or last
        self.assertIn("ride_km", [m["id"] for m in body["metrics"]])
        charts = {c["id"]: c["hideWhenEmpty"] for c in body["weekly"]}
        self.assertEqual((charts["run_km"], charts["run_calories"], charts["ride_km"]), (True, True, False))
        self.assertEqual(metric(self.get("2026-08-24"), "run_km")["value"], 5.0)  # the week of the run

    def test_heart_rate_and_suffer_score_cards_only_with_data(self) -> None:
        self.activity(("tester", "1", "Ride", "2026-11-24T08:00:00Z", 60.0, 120.0, 30.0, 200.0, None))
        ids = [m["id"] for m in self.get()["metrics"]]
        self.assertNotIn("heartrate", ids)  # no heart-rate strap
        self.assertNotIn("suffer_score", ids)  # Strava sent no score
        with get_connection() as conn:
            conn.execute("UPDATE strava_activities SET average_heartrate = 150 WHERE strava_id = '1'")
        self.assertEqual(metric(self.get(), "heartrate")["value"], 150.0)
        with get_connection() as conn:
            conn.execute("UPDATE strava_activities SET suffer_score = 42 WHERE strava_id = '1'")
        self.assertEqual(metric(self.get(), "suffer_score")["value"], 42.0)

    def test_weekly_charts_fill_empty_weeks_and_stop_at_the_week(self) -> None:
        self.activity(
            ("tester", "1", "Ride", "2026-11-03T08:00:00Z", 20.0, 60.0, 20.0, None, None),
            ("tester", "2", "Ride", "2026-11-17T08:00:00Z", 40.0, 90.0, 26.0, None, None),
            ("tester", "3", "Ride", "2026-11-24T08:00:00Z", 50.0, 90.0, 33.0, None, None),
        )
        points = weekly(self.get("2026-11-16"), "ride_km")
        self.assertEqual([p["date"] for p in points], ["2026-11-02", "2026-11-09", "2026-11-16"])
        self.assertEqual([p["value"] for p in points], [20.0, 0.0, 40.0])

    def test_weight_paired_with_each_ride(self) -> None:
        with get_connection() as conn:
            conn.execute("INSERT INTO body_metrics (username, date, weight_lb, source) VALUES ('tester', '2026-11-20', 155, 'apple_health')")
        self.activity(
            ("tester", "1", "Ride", "2026-11-17T08:00:00Z", 30.0, 60.0, 30.0, 150.0, None),
            ("tester", "2", "Ride", "2026-11-24T08:00:00Z", 60.0, 120.0, 31.0, 200.0, None),
        )
        self.assertEqual(self.get()["weightVsRides"], [{"date": "2026-11-24", "weight": 155.0, "speed": 31.0, "watts": 200.0}])

    def test_planned_rides(self) -> None:
        self.assertEqual(self.client.get("/api/planned-rides").json()["rides"], [])
        saved = self.client.put("/api/planned-rides/2026-11-28", {"durationMin": 150, "notes": " Group ride "})
        self.assertEqual(saved.status_code, 200, saved.body)
        self.assertEqual(saved.json()["rides"], [{"date": "2026-11-28", "durationMin": 150.0, "notes": "Group ride"}])
        # Same day again replaces it, blank notes included.
        replaced = self.client.put("/api/planned-rides/2026-11-28", {"durationMin": 90, "notes": ""}).json()["rides"]
        self.assertEqual(replaced, [{"date": "2026-11-28", "durationMin": 90.0, "notes": None}])
        self.client.put("/api/planned-rides/2026-11-25", {"durationMin": 60})
        self.assertEqual([r["date"] for r in self.client.get("/api/planned-rides").json()["rides"]], ["2026-11-25", "2026-11-28"])
        self.assertEqual([r["date"] for r in self.client.delete("/api/planned-rides/2026-11-25").json()["rides"]], ["2026-11-28"])
        with get_connection() as conn:
            self.assertEqual([tuple(row) for row in conn.execute("SELECT username FROM planned_rides")], [("tester",)])

    def test_planned_ride_validation(self) -> None:
        self.assertEqual(self.client.put("/api/planned-rides/2026-11-24", {"durationMin": 60}).status_code, 422)  # in the past
        self.assertEqual(self.client.put("/api/planned-rides/2026-11-30", {"durationMin": 5}).status_code, 422)
        self.assertEqual(self.client.put("/api/planned-rides/2026-02-30", {"durationMin": 60}).status_code, 422)
        self.assertEqual(self.client.put("/api/planned-rides/tomorrow", {"durationMin": 60}).status_code, 422)
        self.assertEqual(Client(app).put("/api/planned-rides/2026-11-30", {"durationMin": 60}).status_code, 401)

    def test_other_users_rides_are_not_touched(self) -> None:
        with get_connection() as conn:
            conn.execute("INSERT INTO planned_rides (username, date, duration_min) VALUES ('other', '2026-11-28', 60)")
        self.assertEqual(self.client.get("/api/planned-rides").json()["rides"], [])
        self.client.delete("/api/planned-rides/2026-11-28")
        with get_connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM planned_rides").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()

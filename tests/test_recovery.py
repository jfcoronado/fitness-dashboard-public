"""Recovery page endpoint tests. Run: .venv/bin/python -m unittest discover -s tests -t ."""
from __future__ import annotations

import unittest
from unittest import mock

import pandas as pd

from tests.support import TEST_PASSWORD, reset_tables  # noqa: I001  (sets up the test env first)

from api.main import app
from src.database import get_connection
from tests.asgi_client import Client

THIS_WEEK = pd.Timestamp("2026-11-23")  # a Monday


def metric(body: dict, metric_id: str) -> dict:
    return next(m for m in body["metrics"] if m["id"] == metric_id)


class RecoveryTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_tables("ultrahuman_daily")
        self.client = Client(app)
        self.assertEqual(self.client.post("/api/auth/login", {"username": "tester", "password": TEST_PASSWORD}).status_code, 200)
        patcher = mock.patch("api.routes.recovery.current_week_start", return_value=THIS_WEEK)
        patcher.start()
        self.addCleanup(patcher.stop)

    def record(self, *rows: tuple) -> None:
        """Rows of (username, date, sleep score, HRV, resting HR, stress, source)."""
        with get_connection() as conn:
            conn.executemany(
                "INSERT INTO ultrahuman_daily (username, date, sleep_score, hrv_ms, resting_heart_rate, stress_score, source) VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )

    def get(self, week: str | None = None) -> dict:
        response = self.client.get("/api/recovery" + (f"?week={week}" if week else ""))
        self.assertEqual(response.status_code, 200, response.body)
        return response.json()

    def test_empty(self) -> None:
        body = self.get()
        self.assertEqual((body["week"], body["hasData"]), ("2026-11-23", False))
        self.assertIsNone(metric(body, "hrv_ms")["value"])
        self.assertEqual(len(body["series"]), 6)
        self.assertEqual(body["missing"][:2], ["Activity minutes", "Stress"])
        self.assertEqual([m["id"] for m in body["metrics"]], ["sleep_score", "sleep_duration_hours", "recovery_score", "hrv_ms", "resting_heart_rate", "steps"])
        self.assertIsNone(body["temperatureWarning"])
        self.assertEqual(body["sources"], [])

    def test_week_averages_against_the_previous_week(self) -> None:
        self.record(
            ("tester", "2026-11-17", 70, 40, 60, None, "ultrahuman"),
            ("tester", "2026-11-23", 80, 50, 55, None, "ultrahuman"),
            ("tester", "2026-11-24", 90, 60, 53, 30, "garmin"),
            ("other", "2026-11-24", 10, 10, 90, None, "ultrahuman"),
        )
        body = self.get()
        self.assertTrue(body["hasData"])
        self.assertEqual({k: metric(body, "sleep_score")[k] for k in ("value", "previous")}, {"value": 85.0, "previous": 70.0})
        self.assertEqual(metric(body, "resting_heart_rate")["value"], 54.0)
        self.assertEqual(metric(body, "resting_heart_rate")["goodWhen"], "down")
        self.assertIsNone(metric(body, "steps")["value"])
        hrv = next(s for s in body["series"] if s["id"] == "hrv_ms")
        self.assertEqual([p["value"] for p in hrv["points"]], [40.0, 50.0, 60.0])
        self.assertIn("stress_score", [s["id"] for s in body["series"]])
        self.assertEqual(sorted((s["name"], s["days"]) for s in body["sources"]), [("garmin", 1), ("ultrahuman", 2)])

    def test_history_stops_at_the_selected_week(self) -> None:
        self.record(("tester", "2026-11-17", 70, 40, 60, None, "ultrahuman"), ("tester", "2026-11-24", 90, 60, 53, None, "ultrahuman"))
        body = self.get("2026-11-16")
        sleep = next(s for s in body["series"] if s["id"] == "sleep_score")
        self.assertEqual(sleep["points"], [{"date": "2026-11-17", "value": 70.0}])
        self.assertIsNone(metric(body, "sleep_score")["previous"])

    def test_ring_extras_show_once_recorded(self) -> None:
        with get_connection() as conn:
            conn.executemany(
                "INSERT INTO ultrahuman_daily (username, date, vo2_max, deep_sleep_hours, sleep_efficiency) VALUES (?, ?, ?, ?, ?)",
                [("tester", "2026-11-17", 43, 1.2, 88), ("tester", "2026-11-24", 44, 1.6, 92)],
            )
        body = self.get()
        ids = [m["id"] for m in body["metrics"]]
        self.assertIn("vo2_max", ids)
        self.assertNotIn("rem_sleep_hours", ids)
        self.assertEqual({k: metric(body, "vo2_max")[k] for k in ("value", "previous")}, {"value": 44.0, "previous": 43.0})
        self.assertEqual(metric(body, "deep_sleep_hours")["value"], 1.6)
        self.assertIn("sleep_efficiency", [s["id"] for s in body["series"]])

    def test_warm_night_against_the_usual(self) -> None:
        # Ten nights around 33.5 °C, then a night at 34.3 °C in the selected week.
        nights = [(f"2026-11-{day:02d}", 33.5 + (0.1 if day % 2 else -0.1)) for day in range(10, 20)]
        nights += [("2026-11-23", 33.6), ("2026-11-25", 34.3)]
        with get_connection() as conn:
            conn.executemany("INSERT INTO ultrahuman_daily (username, date, skin_temp_c) VALUES ('tester', ?, ?)", nights)
        body = self.get()
        self.assertEqual(body["temperatureWarning"], {"date": "2026-11-25", "value": 0.7})
        # Usual 33.5 on the 23rd (+0.1) and 33.6 on the 25th (+0.7).
        self.assertAlmostEqual(metric(body, "temp_deviation_c")["value"], 0.4)
        deviation = next(s for s in body["series"] if s["id"] == "temp_deviation_c")
        # The first seven nights have no usual yet.
        self.assertEqual(deviation["points"][0]["date"], "2026-11-17")
        self.assertIsNone(self.get("2026-11-16")["temperatureWarning"])

    def test_the_rings_own_deviation_wins(self) -> None:
        with get_connection() as conn:
            conn.execute("INSERT INTO ultrahuman_daily (username, date, skin_temp_c, temp_deviation_c) VALUES ('tester', '2026-11-24', 33.0, 0.6)")
        self.assertEqual(self.get()["temperatureWarning"], {"date": "2026-11-24", "value": 0.6})

    def test_bad_weeks_and_sign_in(self) -> None:
        self.assertEqual(self.client.get("/api/recovery?week=nope").status_code, 422)
        self.assertEqual(self.client.get("/api/recovery?week=2026-01-05").status_code, 404)
        self.assertEqual(Client(app).get("/api/recovery").status_code, 401)


if __name__ == "__main__":
    unittest.main()

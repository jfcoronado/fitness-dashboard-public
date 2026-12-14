"""Body page endpoint tests. Run: .venv/bin/python -m unittest discover -s tests -t ."""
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


class BodyTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_tables("body_metrics")
        self.client = Client(app)
        self.assertEqual(self.client.post("/api/auth/login", {"username": "tester", "password": TEST_PASSWORD}).status_code, 200)
        patcher = mock.patch("api.routes.body.current_week_start", return_value=THIS_WEEK)
        patcher.start()
        self.addCleanup(patcher.stop)

    def weigh(self, *rows: tuple) -> None:
        with get_connection() as conn:
            conn.executemany(
                "INSERT INTO body_metrics (username, date, weight_lb, body_fat_pct, visceral_fat, source) VALUES ('tester', ?, ?, ?, ?, ?)",
                # (date, weight, body fat, visceral fat); missing trailing values are NULL.
                [(*row, *[None] * (4 - len(row)), "apple_health") for row in rows],
            )

    def get(self, week: str | None = None) -> dict:
        response = self.client.get("/api/body" + (f"?week={week}" if week else ""))
        self.assertEqual(response.status_code, 200, response.body)
        return response.json()

    def test_empty(self) -> None:
        body = self.get()
        self.assertEqual((body["week"], body["hasData"], body["latestWeekWithData"]), ("2026-11-23", False, None))
        self.assertIsNone(metric(body, "weight")["value"])
        self.assertEqual([s["id"] for s in body["series"]], ["weight_lb", "body_fat_pct", "lean_body_mass_lb", "bmi"])
        self.assertIn("Visceral fat", body["missing"])
        self.assertEqual(body["weeklyWeight"], [])

    def test_week_values_and_previous_week(self) -> None:
        self.weigh(("2026-10-26", 160.0), ("2026-11-17", 156.0, 25.0), ("2026-11-24", 155.0, 24.0), ("2026-11-26", 154.0, 20.0, 9))
        body = self.get()
        self.assertTrue(body["hasData"])
        self.assertEqual((metric(body, "weight")["value"], metric(body, "weight")["previous"]), (154.0, 156.0))
        self.assertEqual(metric(body, "week_change")["value"], -1.0)
        self.assertEqual(metric(body, "month_change")["value"], -2.0)  # 30 days back reaches Nov 17, not Oct 26
        self.assertEqual(metric(body, "fat_mass")["value"], 30.8)
        self.assertEqual(metric(body, "lean_mass")["value"], 123.2)  # estimated: no measured lean mass
        self.assertIn("visceral_fat", [s["id"] for s in body["series"]])
        self.assertNotIn("Visceral fat", body["missing"])

    def test_history_stops_at_the_selected_week(self) -> None:
        self.weigh(("2026-11-10", 158.0), ("2026-11-11", 157.0), ("2026-11-24", 155.0))
        body = self.get("2026-11-09")
        weight = next(s for s in body["series"] if s["id"] == "weight_lb")
        self.assertEqual(weight["points"], [{"date": "2026-11-10", "value": 158.0}, {"date": "2026-11-11", "value": 157.0}])
        self.assertEqual(body["weeklyWeight"], [{"date": "2026-11-09", "value": 157.5}])
        self.assertEqual(body["latestWeekWithData"], "2026-11-23")

    def test_changes_ignore_weigh_ins_older_than_their_window(self) -> None:
        self.weigh(("2026-06-01", 160.0), ("2026-06-20", 156.0))
        body = self.get()  # the current week, months after the last weigh-in
        self.assertIsNone(metric(body, "month_change")["value"])
        self.assertIsNone(metric(body, "week_change")["value"])

    def test_other_users_and_bad_weeks(self) -> None:
        with get_connection() as conn:
            conn.execute("INSERT INTO body_metrics (username, date, weight_lb, source) VALUES ('other', '2026-11-24', 150, 'apple_health')")
        self.assertFalse(self.get()["hasData"])
        self.assertEqual(self.client.get("/api/body?week=nope").status_code, 422)
        self.assertEqual(self.client.get("/api/body?week=2026-01-05").status_code, 404)

    def test_requires_sign_in(self) -> None:
        self.assertEqual(Client(app).get("/api/body").status_code, 401)


if __name__ == "__main__":
    unittest.main()

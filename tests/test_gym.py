"""Gym page and manual-entry endpoint tests. Run: .venv/bin/python -m unittest discover -s tests -t ."""
from __future__ import annotations

import unittest
from unittest import mock

import pandas as pd

from tests.support import TEST_PASSWORD, reset_tables  # noqa: I001  (sets up the test env first)

from api.main import app
from src.database import get_connection
from tests.asgi_client import Client

THIS_WEEK = pd.Timestamp("2026-11-23")  # a Monday
ENTRY = {"date": "2026-11-24", "workoutType": "Strength", "muscleGroup": "Legs", "exercise": " Squat ", "sets": 3, "reps": 5, "weightLb": 200}


def metric(body: dict, metric_id: str) -> dict:
    return next(m for m in body["metrics"] if m["id"] == metric_id)


class GymTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_tables("gym_sessions")
        self.client = Client(app)
        self.assertEqual(self.client.post("/api/auth/login", {"username": "tester", "password": TEST_PASSWORD}).status_code, 200)
        patcher = mock.patch("api.routes.gym.current_week_start", return_value=THIS_WEEK)
        patcher.start()
        self.addCleanup(patcher.stop)

    def hevy(self, *rows: tuple) -> None:
        """Hevy sets: (username, workout id, date, title, exercise, reps, weight, calories, notes)."""
        with get_connection() as conn:
            conn.executemany(
                "INSERT INTO gym_sessions (username, hevy_workout_id, date, workout_type, muscle_group, exercise, sets, reps, weight_lb, calories, notes, source)"
                " VALUES (?, ?, ?, ?, 'Chest', ?, 1, ?, ?, ?, ?, 'hevy')",
                rows,
            )

    def get(self, week: str | None = None) -> dict:
        response = self.client.get("/api/gym" + (f"?week={week}" if week else ""))
        self.assertEqual(response.status_code, 200, response.body)
        return response.json()

    def test_empty(self) -> None:
        body = self.get()
        self.assertFalse(body["hasData"])
        self.assertEqual((body["sessions"], body["muscleGroups"], body["progress"]), ([], [], []))
        self.assertIsNone(metric(body, "sessions")["value"])
        self.assertIn("Legs", body["options"]["muscleGroups"])

    def test_hevy_sets_grouped_into_sessions_without_counting_warmups(self) -> None:
        self.hevy(
            ("tester", "w1", "2026-11-24", "Push", "Bench Press", 10, 95, 10, "calories_estimated | set_type=warmup"),
            ("tester", "w1", "2026-11-24", "Push", "Bench Press", 8, 135, 10, "calories_estimated"),
            ("tester", "w1", "2026-11-24", "Push", "Bench Press", 8, 135, 10, None),
            ("tester", "w2", "2026-11-26", "Pull", "Row", 10, 100, 20, None),
            ("other", "w9", "2026-11-24", "Push", "Bench Press", 1, 500, 99, None),
        )
        body = self.get()
        self.assertEqual(metric(body, "sessions")["value"], 2.0)
        self.assertEqual(metric(body, "sets")["value"], 3.0)
        self.assertEqual(metric(body, "volume")["value"], 950 + 2160 + 1000)
        self.assertEqual(metric(body, "calories")["value"], 50.0)
        self.assertEqual([s["title"] for s in body["sessions"]], ["Pull", "Push"])
        bench = body["sessions"][1]["exercises"][0]
        self.assertEqual(bench["sets"], ["10 × 95 lb (warm-up)", "8 × 135 lb", "8 × 135 lb"])
        self.assertEqual((bench["workingSets"], bench["topWeight"], bench["ids"]), (2.0, 135.0, []))
        progress = next(p for p in body["progress"] if p["exercise"] == "Bench Press")
        self.assertEqual(progress["points"], [{"date": "2026-11-24", "value": 135.0}])

    def test_add_and_delete_a_manual_entry(self) -> None:
        added = self.client.post("/api/gym/entries", ENTRY)
        self.assertEqual(added.status_code, 201, added.body)
        self.assertEqual(added.json()["week"], "2026-11-23")
        body = self.get()
        session = body["sessions"][0]
        self.assertEqual((session["title"], session["source"]), ("Strength", "manual"))
        squat = session["exercises"][0]
        self.assertEqual((squat["name"], squat["sets"], squat["volume"]), ("Squat", ["3 × 5 @ 200 lb"], 3000.0))
        self.assertEqual(metric(body, "sets")["value"], 3.0)
        self.assertEqual(body["muscleGroups"], [{"name": "Legs", "volume": 3000.0}])

        self.assertEqual(self.client.delete(f"/api/gym/entries/{squat['ids'][0]}").status_code, 204)
        self.assertEqual(self.get()["sessions"], [])
        self.assertEqual(self.client.delete(f"/api/gym/entries/{squat['ids'][0]}").status_code, 404)

    def test_hevy_and_other_users_entries_cannot_be_deleted(self) -> None:
        self.hevy(("tester", "w1", "2026-11-24", "Push", "Bench Press", 8, 135, 10, None))
        with get_connection() as conn:
            conn.execute("INSERT INTO gym_sessions (username, date, exercise, sets, reps, source) VALUES ('other', '2026-11-24', 'Curl', 3, 10, 'manual')")
            ids = [row[0] for row in conn.execute("SELECT id FROM gym_sessions")]
        for entry_id in ids:
            self.assertEqual(self.client.delete(f"/api/gym/entries/{entry_id}").status_code, 404)
        with get_connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM gym_sessions").fetchone()[0], 2)

    def test_entry_validation(self) -> None:
        for change in ({"exercise": "  "}, {"sets": 0}, {"muscleGroup": "Ears"}, {"date": "2999-01-01"}, {"date": "nope"}):
            self.assertEqual(self.client.post("/api/gym/entries", {**ENTRY, **change}).status_code, 422, change)
        self.assertEqual(Client(app).post("/api/gym/entries", ENTRY).status_code, 401)
        self.assertEqual(Client(app).delete("/api/gym/entries/1").status_code, 401)


if __name__ == "__main__":
    unittest.main()

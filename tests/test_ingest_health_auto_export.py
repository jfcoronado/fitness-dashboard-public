"""Health Auto Export ingest endpoint tests. Run: .venv/bin/python -m unittest discover -s tests -t ."""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from tests.support import reset_tables  # noqa: I001  (sets up the test env first)

from api.main import app
from src.api_tokens import create_api_token
from src.database import query_df
from tests.asgi_client import Client

URL = "/api/ingest/health-auto-export"
SAMPLE = json.loads((Path(__file__).parent / "fixtures" / "health_auto_export.json").read_text())


def rows(username: str = "tester") -> list[dict]:
    df = query_df(
        "SELECT date, weight_lb, body_fat_pct, bmi, lean_body_mass_lb, basal_metabolic_rate, source "
        "FROM body_metrics WHERE username = ? ORDER BY date",
        [username],
    )
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")
    return df.round(2).astype(object).where(df.notna(), None).to_dict("records")


def metric(name: str, units: str, *entries: tuple[str, float]) -> dict:
    return {"name": name, "units": units, "data": [{"date": d, "qty": q} for d, q in entries]}


class HealthAutoExportTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_tables("api_tokens", "body_metrics", "ultrahuman_daily", "strava_activities")
        self.client = Client(app)
        self.token = create_api_token("tester", label="test")

    def send(self, payload, token: str | None = None):
        token = self.token if token is None else token
        return self.client.post(URL, payload, headers={"Authorization": f"Bearer {token}"})

    def test_requires_a_valid_token(self) -> None:
        self.assertEqual(self.client.post(URL, SAMPLE).status_code, 401)
        self.assertEqual(self.send(SAMPLE, token="fdi_not-a-real-token").status_code, 401)
        self.assertEqual(self.client.post(URL, SAMPLE, headers={"Authorization": self.token}).status_code, 401)
        self.assertEqual(rows(), [])

    def test_sample_payload_maps_body_metrics(self) -> None:
        response = self.send(SAMPLE)
        self.assertEqual(response.status_code, 200, response.body)
        body = response.json()
        self.assertEqual(body["dates"], ["2026-12-04", "2026-12-05"])
        self.assertEqual(body["accepted"], 8)
        self.assertEqual(body["workouts_ignored"], 1)
        self.assertEqual({i["type"] for i in body["ignored"]}, {"step_count", "heart_rate"})
        self.assertEqual(
            rows(),
            [
                {"date": "2026-12-04", "weight_lb": 150.8, "body_fat_pct": 18.6, "bmi": None,
                 "lean_body_mass_lb": None, "basal_metabolic_rate": 1802.5, "source": "apple_health"},
                {"date": "2026-12-05", "weight_lb": 150.13, "body_fat_pct": 18.4, "bmi": 25.6,
                 "lean_body_mass_lb": 116.18, "basal_metabolic_rate": 1790.0, "source": "apple_health"},
            ],
        )

    def test_other_metrics_and_workouts_are_not_stored(self) -> None:
        self.send(SAMPLE)
        for table in ("ultrahuman_daily", "strava_activities"):
            self.assertEqual(query_df(f"SELECT COUNT(*) AS n FROM {table}")["n"].iloc[0], 0, table)

    def test_resending_is_idempotent(self) -> None:
        self.send(SAMPLE)
        first = rows()
        for _ in range(3):
            self.assertEqual(self.send(SAMPLE).status_code, 200)
        self.assertEqual(rows(), first)
        self.assertEqual(len(rows()), 2)

    def test_overlapping_sync_updates_the_day_and_keeps_missing_metrics(self) -> None:
        self.send(SAMPLE)
        # The next run (default range: yesterday and today) only has a new weight for today.
        later = {"data": {"metrics": [metric("weight_body_mass", "lb", ("2026-12-05 00:00:00 -0600", 150.4))]}}
        self.assertEqual(self.send(later).json()["dates"], ["2026-12-05"])
        today = rows()[1]
        self.assertEqual((today["weight_lb"], today["body_fat_pct"], today["bmi"]), (150.4, 18.4, 25.6))

    def test_individual_readings_keep_the_latest_weight_and_add_up_resting_energy(self) -> None:
        payload = {
            "data": {
                "metrics": [
                    metric("weight_body_mass", "lb", ("2026-12-05 07:10:00 -0600", 151.2), ("2026-12-05 21:40:00 -0600", 152.0)),
                    # Summarize Data off: the Watch's resting energy arrives in small chunks, here in kJ.
                    metric("basal_energy_burned", "kJ", *[(f"2026-12-05 {h:02d}:00:00 -0600", 313.8) for h in range(24)]),
                    metric("body_fat_percentage", "%", ("2026-12-05 07:10:00 -0600", 0.184)),
                ]
            }
        }
        self.assertEqual(self.send(payload).status_code, 200)
        row = rows()[0]
        self.assertEqual((row["weight_lb"], row["body_fat_pct"]), (152.0, 18.4))
        self.assertAlmostEqual(row["basal_metabolic_rate"], 1800.0, delta=0.5)

    def test_local_date_comes_from_the_sample_offset(self) -> None:
        late = {"data": {"metrics": [metric("weight_body_mass", "lb", ("2026-12-05 23:30:00 -0600", 151.0))]}}
        self.assertEqual(self.send(late).json()["dates"], ["2026-12-05"])

    def test_bad_entries_are_reported_not_stored(self) -> None:
        payload = copy.deepcopy(SAMPLE)
        payload["data"]["metrics"] = [
            metric("weight_body_mass", "", ("2026-12-05 00:00:00 -0600", 151.0)),
            metric("body_mass_index", "count", ("not a date", 25.0)),
            {"name": "lean_body_mass", "units": "lb", "data": [{"date": "2026-12-05 00:00:00 -0600"}]},
        ]
        body = self.send(payload).json()
        self.assertEqual((body["accepted"], body["days_saved"]), (0, 0))
        self.assertEqual(
            [(i["type"], i["reason"]) for i in body["ignored"]],
            [
                ("weight_body_mass", "unit must be kg or lb"),
                ("body_mass_index", "date is missing or not ISO 8601"),
                ("lean_body_mass", "value is not a number"),
            ],
        )

    def test_empty_export_is_fine(self) -> None:
        response = self.send({"data": {"metrics": [], "workouts": []}})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["days_saved"], 0)

    def test_malformed_payloads_are_422(self) -> None:
        for payload in ([], {"data": []}, {"data": {"metrics": {}}}):
            self.assertEqual(self.send(payload).status_code, 422, payload)
        response = self.client.post(URL, raw_body=b"{not json", headers={"Authorization": f"Bearer {self.token}"})
        self.assertEqual(response.status_code, 422)

    def test_payload_too_large(self) -> None:
        from api.routes import ingest

        response = self.client.post(
            URL, raw_body=b" " * (ingest.MAX_HAE_BODY_BYTES + 1), headers={"Authorization": f"Bearer {self.token}"}
        )
        self.assertEqual(response.status_code, 413)


if __name__ == "__main__":
    unittest.main()

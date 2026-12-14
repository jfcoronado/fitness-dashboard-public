"""Ultrahuman payload mapping tests. Run: .venv/bin/python -m unittest discover -s tests -t ."""
from __future__ import annotations

import unittest
from datetime import date

from tests.support import reset_tables  # noqa: F401,I001  (sets up the test env first)

from src.ultrahuman import _map_daily_payload


def payload(*metrics: tuple[str, dict]) -> dict:
    return {"data": {"metric_data": [{"type": kind, "object": obj} for kind, obj in metrics]}, "status": 200}


class MapDailyPayloadTest(unittest.TestCase):
    def test_sleep_with_direct_keys(self) -> None:
        row = _map_daily_payload(
            date(2026, 12, 6),
            payload(
                ("Sleep", {
                    "sleep_score": {"score": 82},
                    "total_sleep": {"minutes": 450},
                    "deep_sleep": {"minutes": 90, "percentage": 20},
                    "rem_sleep": {"seconds": 5400},
                    "sleep_efficiency": {"value": 91},
                    "temperature_deviation": {"value": 0.3},
                    "average_body_temperature": {"value": 35.1},
                }),
                ("vo2_max", {"value": 44, "title": "VO2 Max"}),
            ),
        )
        self.assertEqual(row["date"], "2026-12-06")
        self.assertEqual((row["sleep_score"], row["sleep_duration_hours"]), (82.0, 7.5))
        self.assertEqual((row["deep_sleep_hours"], row["rem_sleep_hours"]), (1.5, 1.5))
        self.assertEqual((row["sleep_efficiency"], row["temp_deviation_c"], row["skin_temp_c"]), (91.0, 0.3, 35.1))
        self.assertEqual(row["vo2_max"], 44.0)

    def test_sleep_with_lists_and_graphs(self) -> None:
        # The shape in Ultrahuman's current developer docs.
        row = _map_daily_payload(
            date(2026, 12, 6),
            payload(("Sleep", {
                "sleep_stages": [
                    {"type": "deep_sleep", "percentage": 18, "stage_time": 5700},
                    {"type": "light_sleep", "percentage": 43, "stage_time": 13800},
                    {"type": "rem_sleep", "percentage": 20, "stage_time": 6300},
                ],
                "quick_metrics": [{"type": "time_in_bed", "value": 32100}, {"type": "sleep_efic", "value": 92}],
                "temp_graph": {"title": "Skin Temperature", "data": [], "gist_object": {"avg": 33.6, "min": 31.9, "max": 34.5}},
            })),
        )
        self.assertAlmostEqual(row["deep_sleep_hours"], 5700 / 3600)
        self.assertEqual(row["rem_sleep_hours"], 1.75)
        self.assertEqual((row["sleep_efficiency"], row["skin_temp_c"]), (92.0, 33.6))
        self.assertIsNone(row["temp_deviation_c"])
        self.assertIsNone(row["vo2_max"])

    def test_missing_everything(self) -> None:
        row = _map_daily_payload(date(2026, 12, 6), {"data": {"metric_data": []}})
        for key in ("vo2_max", "deep_sleep_hours", "rem_sleep_hours", "sleep_efficiency", "skin_temp_c", "temp_deviation_c"):
            self.assertIsNone(row[key], key)


if __name__ == "__main__":
    unittest.main()

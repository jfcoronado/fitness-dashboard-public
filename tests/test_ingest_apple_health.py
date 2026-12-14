"""Apple Health ingest endpoint tests. Run: .venv/bin/python -m unittest discover -s tests -t ."""
from __future__ import annotations

import unittest

from tests.support import reset_tables  # noqa: I001  (sets up the test env first)

from api.main import app
from src.api_tokens import create_api_token, revoke_api_tokens
from src.database import query_df
from tests.asgi_client import Client

URL = "/api/ingest/apple-health"


def rows(username: str = "tester") -> list[dict]:
    df = query_df(
        "SELECT date, weight_lb, body_fat_pct, bmi, lean_body_mass_lb, basal_metabolic_rate, source "
        "FROM body_metrics WHERE username = ? ORDER BY date",
        [username],
    )
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")
    return df.round(2).to_dict("records")


class IngestTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_tables("api_tokens", "body_metrics")
        self.client = Client(app)
        self.token = create_api_token("tester", label="test")

    def send(self, payload, token: str | None = None):
        token = self.token if token is None else token
        return self.client.post(URL, payload, headers={"Authorization": f"Bearer {token}"})

    # --- authentication -------------------------------------------------------------

    def test_requires_a_valid_token(self) -> None:
        payload = {"samples": []}
        self.assertEqual(self.client.post(URL, payload).status_code, 401)
        self.assertEqual(self.send(payload, token="fdi_not-a-real-token").status_code, 401)
        self.assertEqual(self.send(payload).status_code, 200)

    def test_a_new_token_revokes_the_old_one(self) -> None:
        old = self.token
        new = create_api_token("tester")
        self.assertEqual(self.send({"samples": []}, token=old).status_code, 401)
        self.assertEqual(self.send({"samples": []}, token=new).status_code, 200)
        revoke_api_tokens("tester")
        self.assertEqual(self.send({"samples": []}, token=new).status_code, 401)

    def test_session_cookie_is_not_enough(self) -> None:
        from src.accounts import AUTH_COOKIE_NAME, create_user_session

        self.client.cookies[AUTH_COOKIE_NAME] = create_user_session("tester")
        self.assertEqual(self.client.post(URL, {"samples": []}).status_code, 401)

    # --- data handling ----------------------------------------------------------------

    def test_sample_list_with_kg_and_fraction_conversion(self) -> None:
        response = self.send(
            {
                "samples": [
                    {"type": "Body Mass", "value": 68.0, "unit": "kg", "date": "2026-11-24T07:30:00-06:00"},
                    {"type": "Body Fat Percentage", "value": 0.185, "unit": "%", "date": "2026-11-24T07:30:00-06:00"},
                    {"type": "BMI", "value": 25.6, "date": "2026-11-24T07:30:00-06:00"},
                ]
            }
        )
        self.assertEqual(response.status_code, 200, response.body)
        self.assertEqual(response.json()["dates"], ["2026-11-24"])
        row = rows()[0]
        self.assertEqual((row["weight_lb"], row["body_fat_pct"], row["bmi"], row["source"]), (149.91, 18.5, 25.6, "apple_health"))

    def test_shortcut_newline_format_keeps_the_latest_of_each_day(self) -> None:
        response = self.send(
            {
                "weight": {
                    "values": "68,4\n68.0\n67.8",
                    "dates": "2026-11-24T07:00:00-06:00\n2026-11-24T21:00:00-06:00\n2026-11-25T07:00:00-06:00",
                    "unit": "kg",
                }
            }
        )
        self.assertEqual(response.status_code, 200, response.body)
        self.assertEqual([(r["date"], r["weight_lb"]) for r in rows()], [("2026-11-24", 149.91), ("2026-11-25", 149.47)])

    def test_body_built_by_the_iphone_shortcut(self) -> None:
        # What the iPhone Shortcut sends: values arrive as text, the unit as Health names it,
        # and dates in Shortcuts' ISO 8601 format (offset without a colon).
        day = "2026-11-25T07:05:12-0600"
        body = (
            '{"samples":['
            f'{{"type":"weight","value":"68.4","unit":"kg","date":"{day}"}},'
            f'{{"type":"body_fat","value":"18.5","unit":"%","date":"{day}"}},'
            f'{{"type":"bmi","value":"25.7","unit":"count","date":"{day}"}},'
            f'{{"type":"lean_body_mass","value":"52.5","unit":"kg","date":"{day}"}},'
            f'{{"type":"resting_energy","value":"1,712","unit":"kcal","date":"{day}"}}'
            "]}"
        )
        response = self.client.post(URL, headers={"Authorization": f"Bearer {self.token}"}, raw_body=body.encode())
        self.assertEqual(response.status_code, 200, response.body)
        self.assertEqual(response.json()["ignored"], [])
        row = rows()[0]
        self.assertEqual(
            (row["date"], row["weight_lb"], row["body_fat_pct"], row["bmi"], row["lean_body_mass_lb"], row["basal_metabolic_rate"]),
            ("2026-11-25", 150.8, 18.5, 25.7, 115.74, 1712.0),
        )

    def test_one_text_template_with_raw_newlines(self) -> None:
        # The short Shortcut: one Text action, each list variable expands to one item per line
        # (raw newlines inside JSON strings), dates possibly left in iOS's default format.
        body = (
            '{"weight":{"unit":"kg","values":"68.4\n68,1","dates":"Nov 24, 2026 at 7:05 AM\nNov 25, 2026 at 7:02 AM"},'
            '"body_fat":{"values":"0.185","dates":"2026-11-25T07:02:00-06:00"},'
            '"bmi":{"values":"","dates":""}}'
        )
        response = self.client.post(URL, headers={"Authorization": f"Bearer {self.token}"}, raw_body=body.encode())
        self.assertEqual(response.status_code, 200, response.body)
        self.assertEqual(response.json()["ignored"], [])
        saved = rows()
        self.assertEqual([(r["date"], r["weight_lb"]) for r in saved], [("2026-11-24", 150.8), ("2026-11-25", 150.13)])
        self.assertEqual(saved[1]["body_fat_pct"], 18.5)

    def test_local_date_comes_from_the_sample_offset(self) -> None:
        # 23:30 in Mexico City is already the next day in UTC; it must stay on the 24th.
        self.send({"samples": [{"type": "weight", "value": 180, "unit": "lb", "date": "2026-11-24T23:30:00-06:00"}]})
        self.assertEqual(rows()[0]["date"], "2026-11-24")

    def test_resending_is_idempotent_and_never_erases_other_metrics(self) -> None:
        day = "2026-11-24T07:30:00-06:00"
        self.send({"samples": [{"type": "lean_body_mass", "value": 140, "unit": "lb", "date": day}]})
        payload = {"samples": [{"type": "weight", "value": 151, "unit": "lb", "date": day}]}
        self.send(payload)
        self.send(payload)
        self.assertEqual(len(rows()), 1)
        self.assertEqual((rows()[0]["weight_lb"], rows()[0]["lean_body_mass_lb"]), (151.0, 140.0))

    def test_bad_samples_are_reported_not_saved(self) -> None:
        response = self.send(
            {
                "samples": [
                    {"type": "weight", "value": 82, "date": "2026-11-24T07:30:00-06:00"},  # no unit
                    {"type": "steps", "value": 9000, "date": "2026-11-24T07:30:00-06:00"},
                    {"type": "weight", "value": "abc", "unit": "kg", "date": "2026-11-24"},
                    {"type": "weight", "value": 82, "unit": "kg", "date": "yesterday-ish"},
                ]
            }
        )
        self.assertEqual(response.status_code, 200)
        reasons = sorted(item["reason"] for item in response.json()["ignored"])
        self.assertEqual(
            reasons, ["date is missing or not ISO 8601", "unit must be kg or lb", "unknown type", "value is not a number"]
        )
        self.assertEqual(rows(), [])

    def test_resting_energy_scale_value_vs_watch_chunks(self) -> None:
        self.send(
            {
                "samples": [
                    {"type": "basal_energy_burned", "value": "1,712", "date": "2026-11-24T07:30:00-06:00"},
                    {"type": "basal_energy_burned", "value": 60, "date": "2026-11-25T01:00:00-06:00"},
                    {"type": "basal_energy_burned", "value": 65, "date": "2026-11-25T02:00:00-06:00"},
                ]
            }
        )
        self.assertEqual([(r["date"], r["basal_metabolic_rate"]) for r in rows()], [("2026-11-24", 1712.0), ("2026-11-25", 125.0)])

    def test_data_goes_to_the_token_owner_only(self) -> None:
        other_token = create_api_token("other")
        self.send({"samples": [{"type": "weight", "value": 150, "unit": "lb", "date": "2026-11-24"}]}, token=other_token)
        self.assertEqual(rows("tester"), [])
        self.assertEqual(rows("other")[0]["weight_lb"], 150.0)

    def test_malformed_json_is_a_422(self) -> None:
        response = self.client.post(URL, headers={"Authorization": f"Bearer {self.token}"}, raw_body=b"{not json")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.send(["not", "an", "object"]).status_code, 422)


if __name__ == "__main__":
    unittest.main()

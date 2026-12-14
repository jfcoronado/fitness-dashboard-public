"""Scheduled sync of every user's services. Run: .venv/bin/python -m unittest discover -s tests -t ."""
from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

from tests.support import reset_tables  # noqa: I001  (sets up the test env first)

from scripts import sync_all
from src import syncs
from src.accounts import active_username
from src.database import get_connection


class SyncEveryoneTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_tables("sync_runs")
        self.calls: list[tuple[str, str]] = []

        def service(service_id: str, connected_users: set[str], fail: bool = False) -> syncs.Service:
            def run() -> int:
                self.calls.append((active_username(), service_id))
                if fail:
                    raise RuntimeError("token expired")
                return 5

            return syncs.Service(service_id, service_id.title(), lambda: active_username() in connected_users, run)

        fakes = {
            "strava": service("strava", {"tester"}),
            "fatsecret": service("fatsecret", set()),
            "hevy": service("hevy", {"tester", "other"}, fail=True),
            "ultrahuman": service("ultrahuman", {"other"}),
        }
        patcher = mock.patch.dict(syncs.SERVICES, fakes, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_script(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with mock.patch("sys.argv", ["sync_all.py", *args]), redirect_stdout(out):
            code = sync_all.main()
        return code, out.getvalue()

    def test_syncs_each_users_connected_services_as_that_user(self) -> None:
        code, output = self.run_script()
        self.assertEqual(code, 1)  # Hevy failed
        self.assertEqual(sorted(self.calls), [("other", "hevy"), ("other", "ultrahuman"), ("tester", "hevy"), ("tester", "strava")])
        self.assertIn("tester strava: ok (5 rows)", output)
        self.assertIn("tester fatsecret: not connected", output)
        self.assertIn("other hevy: error - token expired", output)
        with get_connection() as conn:
            runs = [tuple(r) for r in conn.execute("SELECT username, service, trigger, status FROM sync_runs ORDER BY id")]
        self.assertEqual(len(runs), 4)
        self.assertTrue(all(r[2] == "scheduled" for r in runs))
        self.assertIn(("tester", "hevy", "scheduled", "error"), runs)

    def test_one_user_and_a_running_sync_is_left_alone(self) -> None:
        syncs.start_run("tester", "strava")  # e.g. a "Sync now" still running
        code, output = self.run_script("--username", "tester")
        self.assertIn("tester strava: already running", output)
        self.assertEqual(self.calls, [("tester", "hevy")])
        self.assertEqual(code, 1)

    def test_unknown_user(self) -> None:
        with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            self.run_script("--username", "nobody")


if __name__ == "__main__":
    unittest.main()

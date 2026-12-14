"""Serving the compiled React app from FastAPI. Run: .venv/bin/python -m unittest discover -s tests -t ."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import tests.support  # noqa: F401  (sets up the test env first)
from api.main import app
from tests.asgi_client import Client


class WebAppTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        dist = Path(tmp.name) / "dist"
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text("<html>app</html>")
        (dist / "assets" / "index-abc123.js").write_text("console.log(1)")
        (dist / "manifest.json").write_text("{}")
        (Path(tmp.name) / "secret.txt").write_text("outside dist")
        patcher = mock.patch.dict(os.environ, {"WEB_DIST": str(dist)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = Client(app)

    def test_any_page_path_gets_the_app(self) -> None:
        for path in ("/", "/body", "/more"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertEqual(response.body, b"<html>app</html>")
            self.assertEqual(response.header_values("cache-control"), ["no-cache"])

    def test_files_are_served_with_the_right_caching(self) -> None:
        asset = self.client.get("/assets/index-abc123.js")
        self.assertEqual(asset.body, b"console.log(1)")
        self.assertIn("immutable", " ".join(asset.header_values("cache-control")))
        self.assertEqual(self.client.get("/manifest.json").header_values("cache-control"), ["no-cache"])

    def test_files_outside_the_build_are_not_reachable(self) -> None:
        response = self.client.get("/%2E%2E/secret.txt")
        self.assertNotEqual(response.body, b"outside dist")

    def test_api_paths_are_not_swallowed(self) -> None:
        self.assertEqual(self.client.get("/api/health").json(), {"status": "ok"})
        missing = self.client.get("/api/does-not-exist")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(self.client.get("/api/me").status_code, 401)

    def test_old_streamlit_links_go_to_the_app(self) -> None:
        for path in ("/streamlit", "/streamlit/", "/streamlit/body-composition"):
            response = self.client.get(path)
            self.assertEqual((response.status_code, response.header_values("location")), (301, ["/"]), path)

    def test_without_a_build_only_the_api_works(self) -> None:
        with mock.patch.dict(os.environ, {"WEB_DIST": "/nonexistent"}):
            self.assertEqual(self.client.get("/").status_code, 404)
            self.assertEqual(self.client.get("/api/health").status_code, 200)


if __name__ == "__main__":
    unittest.main()

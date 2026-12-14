"""A minimal in-process client for the FastAPI app, using only the standard library.

Starlette's TestClient needs an extra HTTP package; this sends requests straight to the
ASGI app and keeps cookies between calls, which is all the API tests need.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from urllib.parse import urlsplit


@dataclass
class Response:
    status_code: int
    headers: list[tuple[str, str]]
    body: bytes

    def json(self):
        return json.loads(self.body or b"null")

    def header_values(self, name: str) -> list[str]:
        return [value for key, value in self.headers if key.lower() == name.lower()]


@dataclass
class Client:
    app: object
    scheme: str = "http"
    cookies: dict[str, str] = field(default_factory=dict)

    def get(self, url: str, headers: dict[str, str] | None = None) -> Response:
        return self.request("GET", url, headers=headers)

    def post(self, url: str, json_body=None, headers: dict[str, str] | None = None, raw_body: bytes | None = None) -> Response:
        return self.request("POST", url, json_body, headers, raw_body)

    def put(self, url: str, json_body=None, headers: dict[str, str] | None = None) -> Response:
        return self.request("PUT", url, json_body, headers)

    def delete(self, url: str, headers: dict[str, str] | None = None) -> Response:
        return self.request("DELETE", url, headers=headers)

    def request(self, method: str, url: str, json_body=None, headers=None, raw_body=None) -> Response:
        return asyncio.run(self._request(method, url, json_body, headers or {}, raw_body))

    async def _request(self, method: str, url: str, json_body, extra_headers: dict[str, str], raw_body) -> Response:
        parts = urlsplit(url)
        body = raw_body if raw_body is not None else json.dumps(json_body).encode() if json_body is not None else b""
        headers = [(b"host", b"testserver")] + [(k.lower().encode(), v.encode()) for k, v in extra_headers.items()]
        if json_body is not None or raw_body is not None:
            headers.append((b"content-type", b"application/json"))
        if self.cookies:
            headers.append((b"cookie", "; ".join(f"{k}={v}" for k, v in self.cookies.items()).encode()))
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": self.scheme,
            "path": parts.path,
            "raw_path": parts.path.encode(),
            "query_string": parts.query.encode(),
            "headers": headers,
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 443 if self.scheme == "https" else 80),
        }
        sent = False

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return {"type": "http.disconnect"}

        status = 500
        response_headers: list[tuple[str, str]] = []
        chunks: list[bytes] = []

        async def send(message):
            nonlocal status, response_headers
            if message["type"] == "http.response.start":
                status = message["status"]
                response_headers = [(k.decode(), v.decode()) for k, v in message.get("headers", [])]
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))

        await self.app(scope, receive, send)
        response = Response(status, response_headers, b"".join(chunks))
        for raw in response.header_values("set-cookie"):
            cookie = SimpleCookie()
            cookie.load(raw)
            for name, morsel in cookie.items():
                if morsel["max-age"] == "0" or not morsel.value or morsel.value == '""':
                    self.cookies.pop(name, None)
                else:
                    self.cookies[name] = morsel.value
        return response

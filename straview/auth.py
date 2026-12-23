"""OAuth 2 login and token refresh.

Strava access tokens last six hours, and every refresh invalidates the previous
refresh token, so new tokens are saved as soon as they arrive.
"""

from __future__ import annotations

import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

from .config import read_json, write_json

AUTHORIZE_URL = "https://www.strava.com/oauth/authorize"
TOKEN_URL = "https://www.strava.com/oauth/token"
# activity:read_all includes "Only Me" activities; both scopes are read-only.
SCOPES = "read,activity:read_all"
REFRESH_MARGIN = 300


class AuthError(Exception):
    """Login is missing, was refused, or has been revoked."""


def _request_tokens(payload: dict[str, Any]) -> dict[str, Any]:
    response = requests.post(TOKEN_URL, data=payload, timeout=30)
    if response.status_code in (400, 401, 403):
        raise AuthError(
            f"Strava rejected the login ({response.status_code}): {response.text}"
        )
    response.raise_for_status()
    return response.json()


class Credentials:
    """Client id, client secret and tokens, kept in one private file."""

    def __init__(self, path: Path):
        self.path = path
        self.data: dict[str, Any] = read_json(path, {})

    def _store(self, tokens: dict[str, Any]) -> None:
        for key in ("access_token", "refresh_token", "expires_at"):
            self.data[key] = tokens[key]
        write_json(self.path, self.data)

    def access_token(self, force_refresh: bool = False) -> str:
        """Return a valid access token, refreshing it when needed."""
        if "refresh_token" not in self.data:
            raise AuthError("Not logged in. Run `straview auth` first.")
        expired = self.data["expires_at"] < time.time() + REFRESH_MARGIN
        if expired or force_refresh:
            self._store(
                _request_tokens(
                    {
                        "client_id": self.data["client_id"],
                        "client_secret": self.data["client_secret"],
                        "grant_type": "refresh_token",
                        "refresh_token": self.data["refresh_token"],
                    }
                )
            )
        return self.data["access_token"]

    def login(
        self, client_id: str, client_secret: str, port: int, open_browser: bool = True
    ) -> dict[str, Any]:
        """Run the browser login and return the athlete Strava sends back."""
        state = secrets.token_urlsafe(24)
        with _CallbackServer(port) as server:
            url = f"{AUTHORIZE_URL}?" + urlencode(
                {
                    "client_id": client_id,
                    "redirect_uri": f"http://localhost:{port}/callback",
                    "response_type": "code",
                    "approval_prompt": "auto",
                    "scope": SCOPES,
                    "state": state,
                }
            )
            print(f"Authorize Straview in your browser:\n\n  {url}\n")
            if open_browser:
                webbrowser.open(url)
            answer = server.wait()

        if answer.get("state") != state:
            raise AuthError("The login response did not match this request.")
        if "code" not in answer:
            raise AuthError(f"Strava refused access: {answer.get('error', 'unknown')}")
        granted = answer.get("scope", "").replace(" ", ",").split(",")
        if not any(scope.startswith("activity:read") for scope in granted):
            raise AuthError(
                "Access to your activities was not granted. Run `straview auth` again "
                "and leave the activity checkboxes ticked."
            )

        tokens = _request_tokens(
            {
                "client_id": client_id,
                "client_secret": client_secret,
                "code": answer["code"],
                "grant_type": "authorization_code",
            }
        )
        self.data = {"client_id": client_id, "client_secret": client_secret}
        self._store(tokens)
        return tokens.get("athlete") or {}


class _CallbackServer(HTTPServer):
    """Local web server that waits for Strava's redirect."""

    def __init__(self, port: int):
        super().__init__(("127.0.0.1", port), _CallbackHandler)
        self.answer: dict[str, str] | None = None

    def wait(self) -> dict[str, str]:
        while self.answer is None:
            self.handle_request()
        return self.answer


class _CallbackHandler(BaseHTTPRequestHandler):
    server: _CallbackServer

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if url.path != "/callback":
            self.send_error(404)
            return
        self.server.answer = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"Done. You can close this tab and return to the terminal.")

    def log_message(self, *args: Any) -> None:
        """Keep the authorization code out of the terminal."""

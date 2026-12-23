"""A small client for the read side of the Strava API v3."""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Iterator, Sequence
from typing import Any

import requests

from .auth import Credentials
from .config import credentials_path

# Strava announced https://api-v3.strava.com as the new base URL, available from
# 4 January 2027. Set STRAVA_API_BASE_URL to switch without changing the code.
DEFAULT_BASE_URL = "https://www.strava.com/api/v3"
PAGE_SIZE = 200
MAX_ATTEMPTS = 4
RATE_WINDOW = 15 * 60


class StravaError(Exception):
    """The Strava API answered with an error."""


class StravaClient:
    def __init__(
        self, credentials: Credentials | None = None, base_url: str | None = None
    ):
        self.credentials = credentials or Credentials(credentials_path())
        self.base_url = (
            base_url or os.environ.get("STRAVA_API_BASE_URL") or DEFAULT_BASE_URL
        ).rstrip("/")
        self.session = requests.Session()

    def get(self, path: str, **params: Any) -> Any:
        """GET an endpoint, e.g. ``client.get("/athlete/zones")``."""
        refreshed = False
        for attempt in range(1, MAX_ATTEMPTS + 1):
            token = self.credentials.access_token()
            last = attempt == MAX_ATTEMPTS
            try:
                response = self.session.get(
                    f"{self.base_url}/{path.lstrip('/')}",
                    params=params,
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=30,
                )
            except (requests.ConnectionError, requests.Timeout) as error:
                if last:
                    raise StravaError(f"Could not reach Strava: {error}") from error
                time.sleep(2**attempt)
                continue

            if response.ok:
                return response.json()
            if response.status_code == 401 and not refreshed:
                self.credentials.access_token(force_refresh=True)
                refreshed = True
            elif response.status_code == 429 and not last:
                self._wait_for_rate_limit(response)
            elif response.status_code >= 500 and not last:
                time.sleep(2**attempt)
            else:
                raise StravaError(
                    f"GET {path} failed ({response.status_code}): {response.text}"
                )
        raise StravaError(f"GET {path} failed after {MAX_ATTEMPTS} attempts")

    @staticmethod
    def _wait_for_rate_limit(response: requests.Response) -> None:
        """Sleep until the next 15-minute window, or fail if the day is used up."""
        for prefix in ("X-ReadRateLimit", "X-RateLimit"):
            limit = response.headers.get(f"{prefix}-Limit", "")
            usage = response.headers.get(f"{prefix}-Usage", "")
            if "," in limit and "," in usage:
                if int(usage.split(",")[1]) >= int(limit.split(",")[1]):
                    raise StravaError(
                        "Daily Strava rate limit reached. It resets at midnight UTC."
                    )
        delay = RATE_WINDOW - time.time() % RATE_WINDOW + 5
        print(f"Rate limit reached, resuming in {delay:.0f} s", file=sys.stderr)
        time.sleep(delay)

    def athlete(self) -> dict[str, Any]:
        return self.get("/athlete")

    def athlete_stats(self, athlete_id: int) -> dict[str, Any]:
        """Recent, year-to-date and all-time totals, as computed by Strava."""
        return self.get(f"/athletes/{athlete_id}/stats")

    def activities(
        self, after: int | None = None, before: int | None = None
    ) -> Iterator[dict[str, Any]]:
        """Yield activity summaries between two epoch timestamps."""
        params = {"per_page": PAGE_SIZE}
        if after is not None:
            params["after"] = after
        if before is not None:
            params["before"] = before
        page = 1
        # A short page is not necessarily the last one; only an empty page is.
        while batch := self.get("/athlete/activities", page=page, **params):
            yield from batch
            page += 1

    def activity(self, activity_id: int) -> dict[str, Any]:
        """Full detail of one activity: calories, laps, splits, segments."""
        return self.get(f"/activities/{activity_id}")

    def streams(
        self,
        activity_id: int,
        keys: Sequence[str] = ("time", "distance", "latlng", "altitude", "heartrate"),
    ) -> dict[str, Any]:
        """Point-by-point recording of one activity, keyed by stream type."""
        return self.get(
            f"/activities/{activity_id}/streams", keys=",".join(keys), key_by_type="true"
        )

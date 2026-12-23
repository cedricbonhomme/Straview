"""Local copy of the activities, so charts never need the network."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from .activity import Activity
from .client import StravaClient
from .config import read_json, write_json

# Incremental syncs re-read recent weeks to pick up edits, deletions and kudos.
OVERLAP = 30 * 86400


class Store:
    def __init__(self, path: Path):
        self.path = path
        data = read_json(path, {})
        self.athlete: dict[str, Any] = data.get("athlete", {})
        self.raw: list[dict[str, Any]] = data.get("activities", [])

    def sync(self, client: StravaClient, full: bool = False) -> int:
        """Update the local copy and return how many activities were fetched."""
        kept: list[dict[str, Any]] = []
        after = None
        if self.raw and not full:
            after = max(map(_timestamp, self.raw)) - OVERLAP
            kept = [raw for raw in self.raw if _timestamp(raw) <= after]

        athlete = client.athlete()
        fetched = list(client.activities(after=after))
        merged = {raw["id"]: raw for raw in kept + fetched}
        self.athlete = athlete
        self.raw = sorted(merged.values(), key=_timestamp)
        write_json(self.path, {"athlete": self.athlete, "activities": self.raw})
        return len(fetched)

    def activities(self) -> list[Activity]:
        return [Activity.from_api(raw) for raw in self.raw]


def _timestamp(raw: dict[str, Any]) -> int:
    return int(datetime.fromisoformat(raw["start_date"]).timestamp())

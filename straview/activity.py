"""The activity model used by statistics and charts."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

_SPORT_NAMES = {
    "EBikeRide": "E-bike ride",
    "EMountainBikeRide": "E-mountain bike ride",
    "HighIntensityIntervalTraining": "HIIT",
}


def sport_label(sport: str) -> str:
    """Turn ``MountainBikeRide`` into ``Mountain bike ride``."""
    words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", sport)
    return _SPORT_NAMES.get(sport, words.capitalize())


@dataclass(frozen=True)
class Activity:
    id: int
    name: str
    sport: str
    start: datetime  # local wall-clock time where the activity took place
    distance: float  # metres
    moving_time: int  # seconds
    elevation: float  # metres
    kudos: int
    private: bool
    polyline: str

    @classmethod
    def from_api(cls, raw: dict[str, Any]) -> Activity:
        # start_date_local carries a "Z" suffix although it is not UTC.
        start = datetime.fromisoformat(raw["start_date_local"]).replace(tzinfo=None)
        return cls(
            id=raw["id"],
            name=raw.get("name") or "",
            sport=sport_label(raw.get("sport_type") or raw.get("type") or "Workout"),
            start=start,
            distance=raw.get("distance") or 0.0,
            moving_time=raw.get("moving_time") or 0,
            elevation=raw.get("total_elevation_gain") or 0.0,
            kudos=raw.get("kudos_count") or 0,
            private=bool(raw.get("private")) or raw.get("visibility") == "only_me",
            polyline=(raw.get("map") or {}).get("summary_polyline") or "",
        )


def decode_polyline(encoded: str) -> list[tuple[float, float]]:
    """Decode a Google encoded polyline into (latitude, longitude) pairs."""
    points = []
    position = [0, 0]
    axis = shift = value = 0
    for character in encoded:
        chunk = ord(character) - 63
        value |= (chunk & 0x1F) << shift
        shift += 5
        if chunk < 0x20:
            position[axis] += ~(value >> 1) if value & 1 else value >> 1
            if axis == 1:
                points.append((position[0] / 1e5, position[1] / 1e5))
            axis, shift, value = 1 - axis, 0, 0
    return points

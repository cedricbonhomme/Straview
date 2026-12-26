"""Made-up activities, to try the charts without a Strava account."""

from __future__ import annotations

import math
import random
from datetime import date, datetime, time, timedelta

from .activity import Activity

# sport, weight, distance range (km), speed (km/h), climb (m per km), names
_SPORTS = [
    ("Ride", 5, (20, 110), 25, 9, ["Morning ride", "Valley loop", "Long way home"]),
    ("Run", 6, (5, 21), 10.5, 7, ["Lunch run", "Easy run", "Tempo along the river"]),
    ("Trail run", 2, (8, 28), 8.5, 28, ["Forest trails", "Ridge and back"]),
    ("Hike", 1, (6, 20), 4.5, 35, ["Sunday hike", "Up to the viewpoint"]),
    ("Swim", 1, (1, 3), 2.6, 0, ["Pool laps"]),
    ("Weight training", 1, (0, 0), 0, 0, ["Strength session"]),
]

# Runs done again and again: distance (km) and seed of the shape.
_FAVOURITES = [(6.2, 1), (10.4, 2)]


def _loop(rng: random.Random, size: float) -> list[tuple[float, float]]:
    harmonics = [(k, rng.uniform(0, 0.5) / k, rng.uniform(0, 6.3)) for k in range(2, 7)]
    points = []
    for step in range(121):
        angle = step / 120 * 2 * math.pi
        radius = 1 + sum(a * math.sin(k * angle + p) for k, a, p in harmonics)
        points.append(
            (
                49.6 + size * radius * math.sin(angle),
                6.1 + size * radius * math.cos(angle) * rng.uniform(1.45, 1.55),
            )
        )
    return points


def encode_polyline(points: list[tuple[float, float]]) -> str:
    result, previous = [], (0, 0)
    for point in points:
        current = (round(point[0] * 1e5), round(point[1] * 1e5))
        for delta in (current[0] - previous[0], current[1] - previous[1]):
            value = ~(delta << 1) if delta < 0 else delta << 1
            while value >= 0x20:
                result.append(chr((0x20 | value & 0x1F) + 63))
                value >>= 5
            result.append(chr(value + 63))
        previous = current
    return "".join(result)


def demo_activities(end: date, seed: int = 7) -> list[Activity]:
    """Two full years of activities before ``end``'s year, then up to ``end``."""
    rng = random.Random(seed)
    habits = random.Random(seed)  # apart, so that the rest does not depend on them
    activities = []
    day = date(end.year - 2, 1, 1)
    while day <= end:
        season = 0.5 - 0.22 * math.cos((day.timetuple().tm_yday - 15) / 365 * 6.283)
        growth = 1 + 0.12 * (day.year - end.year)
        if rng.random() < season * growth * (1.35 if day.weekday() >= 5 else 0.95):
            sport, _, span, speed, climb, names = rng.choices(
                _SPORTS, weights=[s[1] for s in _SPORTS]
            )[0]
            distance = rng.triangular(span[0], span[1], span[0] + (span[1] - span[0]) / 4)
            hours = distance / (speed * rng.uniform(0.9, 1.1)) if speed else 0.9
            outdoor = distance > 0 and sport != "Swim"
            loop = _loop(rng, distance / 900) if outdoor else []
            if sport == "Run" and habits.random() < 0.4:
                distance, shape = habits.choice(_FAVOURITES)
                hours = distance / (speed * habits.uniform(0.9, 1.1))
                loop = _loop(random.Random(shape), distance / 900)
            hour = rng.choices([7, 8, 9, 12, 17, 18, 19], [5, 7, 4, 4, 3, 5, 2])[0]
            activities.append(
                Activity(
                    id=len(activities) + 1,
                    name=rng.choice(names),
                    sport=sport,
                    start=datetime.combine(day, time(hour, rng.randrange(60))),
                    distance=distance * 1000,
                    moving_time=int(hours * 3600),
                    elevation=distance * climb * rng.uniform(0.6, 1.4),
                    kudos=int(rng.triangular(0, 45, 9)),
                    private=False,
                    polyline=encode_polyline(loop),
                )
            )
        day += timedelta(days=1)
    return activities

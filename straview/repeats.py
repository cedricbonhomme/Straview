"""Find the routes done several times, to compare the times."""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property

from .activity import Activity, decode_polyline

Point = tuple[float, float]

EARTH = 6_371_000.0  # radius in metres
SAMPLES = 60  # points compared along a route
TOLERANCE = 60.0  # metres between two recordings of the same path
SHARE = 0.9  # of a route that has to match
LENGTH = 0.05  # difference allowed in length
PROGRESS = 0.1  # difference allowed in progress along the route, from 0 to 1


@dataclass(frozen=True)
class Route:
    """Activities of one sport along the same path, in the same direction."""

    activities: list[Activity]  # oldest first

    @property
    def sport(self) -> str:
        return self.activities[0].sport

    @property
    def latest(self) -> Activity:
        return self.activities[-1]

    @property
    def distance(self) -> float:
        """The median recorded distance, in metres."""
        return sorted(a.distance for a in self.activities)[len(self.activities) // 2]

    @property
    def fastest(self) -> Activity:
        # By speed: recorded distances vary a little from one time to the next.
        return max(self.activities, key=speed)


def speed(activity: Activity) -> float:
    """Metres per second."""
    return activity.distance / activity.moving_time if activity.moving_time else 0.0


def find_routes(activities: Iterable[Activity], minimum: int = 2) -> list[Route]:
    """The routes done at least ``minimum`` times, the most frequent first."""
    paths = [path for a in activities if (path := _Path(a)).length]
    paths.sort(key=lambda path: (path.activity.start, path.activity.id))
    alike: list[set[int]] = [{index} for index in range(len(paths))]
    for index, path in enumerate(paths):
        for other in range(index):
            if path.same_as(paths[other]):
                alike[index].add(other)
                alike[other].add(index)

    # Take the path that most others match, with those others, then start again.
    # Every member matches that one path, so a route cannot drift into another.
    routes = []
    left = set(range(len(paths)))
    while left:
        centre = max(left, key=lambda index: (len(alike[index] & left), -index))
        members = alike[centre] & left
        if len(members) < max(minimum, 1):
            break
        routes.append(Route([paths[index].activity for index in sorted(members)]))
        left -= members
    return routes


class _Path:
    def __init__(self, activity: Activity):
        self.activity = activity
        points = decode_polyline(activity.polyline)
        # Mercator projection: the same plane for every path, where a metre is drawn
        # larger away from the equator.
        self.points = [
            (EARTH * math.radians(lon), EARTH * math.asinh(math.tan(math.radians(lat))))
            for lat, lon in points
        ]
        self.metre = 1 / math.cos(math.radians(points[0][0])) if points else 1.0
        self.marks = [0.0]  # distance along the path at each point
        for a, b in zip(self.points, self.points[1:]):
            self.marks.append(self.marks[-1] + math.dist(a, b))
        self.length = self.marks[-1]

    @cached_property
    def samples(self) -> list[tuple[float, Point]]:
        """Points at regular intervals, with their progress from 0 to 1."""
        found, segment = [], 0
        for index in range(SAMPLES):
            progress = index / (SAMPLES - 1)
            mark = progress * self.length
            while segment < len(self.points) - 2 and self.marks[segment + 1] < mark:
                segment += 1
            a, b = self.points[segment], self.points[segment + 1]
            size = self.marks[segment + 1] - self.marks[segment]
            part = (mark - self.marks[segment]) / size if size else 0.0
            found.append((progress, (a[0] + (b[0] - a[0]) * part, a[1] + (b[1] - a[1]) * part)))
        # Spread out, so that different routes are told apart after a few points.
        return [found[index * 7 % SAMPLES] for index in range(SAMPLES)]

    def same_as(self, other: _Path) -> bool:
        ours, theirs = self.activity, other.activity
        if ours.sport != theirs.sport:
            return False
        if abs(self.length - other.length) > LENGTH * max(self.length, other.length):
            return False
        return self._follows(other) and other._follows(self)

    def _follows(self, other: _Path) -> bool:
        """Whether this path passes where ``other`` does, at the same moments.

        Comparing the progress tells apart both directions and numbers of laps.
        """
        misses = round((1 - SHARE) * SAMPLES)
        tolerance = TOLERANCE * self.metre
        for progress, point in self.samples:
            low = (progress - PROGRESS) * other.length
            high = (progress + PROGRESS) * other.length
            if not any(
                other.marks[i + 1] >= low
                and other.marks[i] <= high
                and _gap(point, other.points[i], other.points[i + 1]) <= tolerance
                for i in range(len(other.points) - 1)
            ):
                misses -= 1
                if misses < 0:
                    return False
        return True


def _gap(point: Point, a: Point, b: Point) -> float:
    """Distance from a point to a segment."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    size = dx * dx + dy * dy
    part = ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / size if size else 0.0
    part = min(1.0, max(0.0, part))
    return math.hypot(point[0] - a[0] - part * dx, point[1] - a[1] - part * dy)

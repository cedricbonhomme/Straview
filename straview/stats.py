"""Aggregations over a list of activities."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from .activity import Activity


@dataclass(frozen=True)
class Metric:
    title: str
    unit: str
    value: Callable[[Activity], float]


METRICS = {
    "distance": Metric("Distance", "km", lambda a: a.distance / 1000),
    "time": Metric("Moving time", "hours", lambda a: a.moving_time / 3600),
    "elevation": Metric("Elevation gain", "m", lambda a: a.elevation),
    "count": Metric("Activities", "", lambda a: 1),
}


def in_year(activities: Iterable[Activity], year: int) -> list[Activity]:
    return [a for a in activities if a.start.year == year]


def total(activities: Iterable[Activity], metric: str) -> float:
    return sum(METRICS[metric].value(a) for a in activities)


def by_month(activities: Iterable[Activity], metric: str) -> list[float]:
    totals = [0.0] * 12
    for activity in activities:
        totals[activity.start.month - 1] += METRICS[metric].value(activity)
    return totals


def by_sport(activities: Iterable[Activity], metric: str) -> list[tuple[str, float]]:
    """Totals per sport, largest first."""
    totals: dict[str, float] = defaultdict(float)
    for activity in activities:
        totals[activity.sport] += METRICS[metric].value(activity)
    return sorted(totals.items(), key=lambda item: (-item[1], item[0]))


def by_day(activities: Iterable[Activity], metric: str) -> dict[date, float]:
    totals: dict[date, float] = defaultdict(float)
    for activity in activities:
        totals[activity.start.date()] += METRICS[metric].value(activity)
    return dict(totals)


def by_weekday_and_hour(activities: Iterable[Activity]) -> list[list[int]]:
    """Activity counts by start time: ``result[weekday][hour]``, Monday first."""
    counts = [[0] * 24 for _ in range(7)]
    for activity in activities:
        counts[activity.start.weekday()][activity.start.hour] += 1
    return counts


def cumulative(activities: Iterable[Activity], metric: str, end: date) -> list[float]:
    """Running total for every day from 1 January to ``end`` inclusive."""
    days = by_day(activities, metric)
    current, running, result = date(end.year, 1, 1), 0.0, []
    while current <= end:
        running += days.get(current, 0.0)
        result.append(running)
        current += timedelta(days=1)
    return result


def longest_streak(activities: Iterable[Activity]) -> tuple[date, date] | None:
    """First and last day of the longest run of consecutive active days."""
    best = current = None
    for day in sorted({a.start.date() for a in activities}):
        if current and day - current[1] == timedelta(days=1):
            current = (current[0], day)
        else:
            current = (day, day)
        if best is None or current[1] - current[0] > best[1] - best[0]:
            best = current
    return best

"""The standalone charts."""

from __future__ import annotations

from calendar import isleap
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from . import stats
from .activity import Activity, decode_polyline
from .canvas import Canvas, NothingToDraw, number, project, ticks

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
WEEKDAYS = "Mon Tue Wed Thu Fri Sat Sun".split()

WIDTH, HEIGHT = 1200, 675
LEFT, RIGHT, TOP, BOTTOM = 60, 1140, 150, 595


@dataclass(frozen=True)
class Theme:
    surface: str
    ink: str
    muted: str
    grid: str
    baseline: str
    previous: str  # de-emphasised series
    accent: str
    ramp: tuple[str, ...]  # little to much; the first step means "nothing"


THEMES = {
    "light": Theme(
        surface="#ffffff",
        ink="#191919",
        muted="#666666",
        grid="#e7e7e7",
        baseline="#c2c2c2",
        previous="#b0b0b0",
        accent="#257de0",
        ramp=("#efefef", "#b6d5f8", "#6aabf1", "#257de0", "#0f4a96"),
    ),
    "dark": Theme(
        surface="#191919",
        ink="#efefef",
        muted="#9c9c9c",
        grid="#303030",
        baseline="#474747",
        previous="#6a6a6a",
        accent="#338ced",
        ramp=("#2a2a2a", "#0e3d7e", "#1b64be", "#519ced", "#b6d5f8"),
    ),
}


@dataclass(frozen=True)
class Request:
    activities: Sequence[Activity]  # every year, already filtered
    year: int
    end: date  # last day covered in ``year``
    metric: str
    theme: Theme
    source: str

    @property
    def current(self) -> list[Activity]:
        return stats.in_year(self.activities, self.year)

    @property
    def unit(self) -> str:
        return stats.METRICS[self.metric].unit

    @property
    def title(self) -> str:
        return stats.METRICS[self.metric].title

    def amount(self, value: float) -> str:
        return f"{number(value)} {self.unit}".strip()


def _canvas(request: Request, title: str, subtitle: str, height: int = HEIGHT):
    theme = request.theme
    canvas = Canvas(WIDTH, height, theme.surface)
    canvas.text(LEFT, 66, title, 30, theme.ink, "semibold", max_width=RIGHT - LEFT)
    canvas.text(LEFT, 98, subtitle, 17, theme.muted, max_width=RIGHT - LEFT)
    canvas.text(RIGHT, height - 24, request.source, 13, theme.muted, align="right")
    return canvas


def _value_axis(canvas: Canvas, theme: Theme, maximum: float) -> Callable[[float], float]:
    """Draw horizontal gridlines and return the value-to-pixel function."""
    values = ticks(maximum)

    def position(value: float) -> float:
        return BOTTOM - value / values[-1] * (BOTTOM - TOP)

    for value in values:
        color = theme.grid if value else theme.baseline
        canvas.rule(LEFT + 55, RIGHT, position(value), color)
        label = f"{value:,g}"
        canvas.text(LEFT + 43, position(value) + 5, label, 14, theme.muted, align="right")
    return position


def monthly(request: Request) -> Canvas:
    theme = request.theme
    values = stats.by_month(request.current, request.metric)
    canvas = _canvas(
        request,
        f"{request.title} by month, {request.year}",
        f"{request.amount(sum(values))} in total",
    )
    position = _value_axis(canvas, theme, max(values))
    slot = (RIGHT - LEFT - 55) / 12
    peak = values.index(max(values))
    for month, value in enumerate(values):
        center = LEFT + 55 + slot * (month + 0.5)
        canvas.column(center - 12, 24, BOTTOM, position(value), theme.accent)
        canvas.text(center, BOTTOM + 26, MONTHS[month], 14, theme.muted, align="center")
        if month == peak:
            label = request.amount(value)
            canvas.text(
                center, position(value) - 10, label, 15, theme.ink, "semibold", "center"
            )
    return canvas


def sports(request: Request) -> Canvas:
    theme = request.theme
    ranked = [item for item in stats.by_sport(request.current, request.metric) if item[1]]
    if not ranked:
        raise NothingToDraw(f"No {request.title.lower()} recorded in {request.year}.")
    if len(ranked) > 10:
        ranked = ranked[:9] + [("Other sports", sum(value for _, value in ranked[9:]))]
    height = 180 + 44 * len(ranked)
    canvas = _canvas(
        request,
        f"{request.title} by sport, {request.year}",
        f"{request.amount(sum(value for _, value in ranked))} in total",
        height,
    )
    largest = max(value for _, value in ranked)
    start, room = LEFT + 220, RIGHT - LEFT - 220 - 130
    for row, (sport, value) in enumerate(ranked):
        y = 135 + 44 * row
        canvas.text(start - 16, y + 17, sport, 16, theme.ink, align="right", max_width=200)
        width = value / largest * room
        canvas.bar(start, y, width, 24, theme.accent)
        canvas.text(start + width + 10, y + 17, request.amount(value), 15, theme.ink)
    canvas.line(
        [(start, 125), (start, 135 + 44 * len(ranked) - 10)], theme.baseline, 1
    )
    return canvas


def cumulative(request: Request) -> Canvas:
    """This year's running total against up to three previous years."""
    theme = request.theme
    years = sorted({a.start.year for a in request.activities if a.start.year < request.year})
    series = {
        year: stats.cumulative(request.activities, request.metric, date(year, 12, 31))
        for year in years[-3:]
    }
    series[request.year] = stats.cumulative(
        request.activities, request.metric, request.end
    )
    subtitle = f"{request.amount(series[request.year][-1])} so far in {request.year}"
    if request.end == date(request.year, 12, 31):
        subtitle = f"{request.amount(series[request.year][-1])} in {request.year}"
    canvas = _canvas(request, f"{request.title}, running total", subtitle)
    position = _value_axis(canvas, theme, max(values[-1] for values in series.values()))

    left, right = LEFT + 55, RIGHT - 70
    for month, name in enumerate(MONTHS):
        x = left + (date(2025, month + 1, 15).timetuple().tm_yday / 365) * (right - left)
        canvas.text(x, BOTTOM + 26, name, 14, theme.muted, align="center")

    labels = []
    for year, values in series.items():
        current = year == request.year
        color = theme.accent if current else theme.previous
        points = [
            (left + day / (365 + isleap(year) - 1) * (right - left), position(value))
            for day, value in enumerate(values)
        ]
        if current:
            canvas.area(points, BOTTOM, color)
        canvas.line(points, color, 2, zorder=3 if current else 2)
        canvas.dot(*points[-1], 4, color)
        labels.append((points[-1][1], points[-1][0], year, current))

    # Spread the year labels vertically and tie each one to its line.
    labels.sort()
    heights = [label[0] for label in labels]
    for index in range(1, len(heights)):
        heights[index] = max(heights[index], heights[index - 1] + 20)
    overflow = max(0, heights[-1] - BOTTOM)
    for (y, x, year, current), height in zip(labels, heights, strict=True):
        height -= overflow
        canvas.line([(x + 8, y), (right + 24, height)], theme.baseline, 1)
        ink, weight = (theme.ink, "semibold") if current else (theme.muted, "normal")
        canvas.text(right + 30, height + 5, str(year), 15, ink, weight)
    return canvas


def level(value: float, maximum: float, steps: int) -> int:
    """Map a value to a ramp step: 0 for nothing, then equal quarters."""
    if value <= 0:
        return 0
    return min(steps, 1 + int(value / maximum * steps))


def _scale(canvas: Canvas, theme: Theme, x: float, y: float, maximum: str) -> None:
    """Colour legend for the two heatmaps."""
    x += canvas.text(x, y, "0", 14, theme.muted) + 8
    for color in theme.ramp:
        canvas.cell(x, y - 13, 16, color, 3)
        x += 18
    canvas.text(x + 6, y, maximum, 14, theme.muted)


def calendar(request: Request) -> Canvas:
    theme = request.theme
    days = stats.by_day(request.current, request.metric)
    canvas = _canvas(
        request,
        f"{len(days)} active days in {request.year}",
        f"{request.title} per day",
        370,
    )
    maximum = max(days.values()) or 1
    first = date(request.year, 1, 1)
    pitch, left, top = 19.4, LEFT + 48, 155
    for index in (0, 2, 4, 6):
        canvas.text(LEFT, top + index * pitch + 14, WEEKDAYS[index], 14, theme.muted)
    day = first
    while day <= request.end:
        week = ((day - first).days + first.weekday()) // 7
        x, y = left + week * pitch, top + day.weekday() * pitch
        step = level(days.get(day, 0), maximum, len(theme.ramp) - 1)
        canvas.cell(x, y, pitch - 2.4, theme.ramp[step], 3)
        if day.day == 1:
            shift = pitch if day.weekday() else 0
            canvas.text(x + shift, top - 10, MONTHS[day.month - 1], 14, theme.muted)
        day += timedelta(days=1)
    _scale(canvas, theme, left, top + 7 * pitch + 32, request.amount(maximum))
    return canvas


def rhythm(request: Request) -> Canvas:
    theme = request.theme
    counts = stats.by_weekday_and_hour(request.current)
    canvas = _canvas(
        request,
        f"When you start, {request.year}",
        "Activities by weekday and local start hour",
        520,
    )
    maximum = max(map(max, counts))
    pitch_x, pitch_y, left, top = 42.5, 40, LEFT + 60, 130
    for weekday, row in enumerate(counts):
        y = top + weekday * pitch_y
        canvas.text(LEFT, y + 24, WEEKDAYS[weekday], 15, theme.muted)
        for hour, count in enumerate(row):
            step = level(count, maximum, len(theme.ramp) - 1)
            x = left + hour * pitch_x
            canvas.rect(x, y, pitch_x - 2, pitch_y - 2, theme.ramp[step])
    for hour in range(0, 24, 3):
        x = left + hour * pitch_x
        canvas.text(x, top + 7 * pitch_y + 22, f"{hour:02}:00", 14, theme.muted)
    plural = "activity" if maximum == 1 else "activities"
    _scale(canvas, theme, left, top + 7 * pitch_y + 66, f"{maximum} {plural}")
    return canvas


def draw_routes(
    canvas: Canvas,
    routes: Sequence[Sequence[tuple[float, float]]],
    box: tuple[float, float, float, float],
    color: str,
    width: float,
) -> None:
    """Draw every route in its own cell of a grid filling ``box``."""
    x, y, w, h = box
    columns = 1
    while columns * int(h / (w / columns)) < len(routes):
        columns += 1
    pitch = w / columns
    inner = pitch * 0.74
    canvas.lines(
        [
            project(
                route,
                x + (index % columns) * pitch + (pitch - inner) / 2,
                y + (index // columns) * pitch + (pitch - inner) / 2,
                inner,
                inner,
            )
            for index, route in enumerate(routes)
        ],
        color,
        width,
    )


def recorded_routes(activities: Sequence[Activity]) -> list[list[tuple[float, float]]]:
    ordered = sorted(activities, key=lambda a: a.start)
    routes = (decode_polyline(a.polyline) for a in ordered)
    return [route for route in routes if len(route) > 1]


def routes(request: Request) -> Canvas:
    found = recorded_routes(request.current)
    if not found:
        raise NothingToDraw(f"No activity in {request.year} has a GPS route.")
    canvas = _canvas(
        request,
        f"{len(found)} routes in {request.year}",
        "In date order, each scaled to its own cell",
        1500,
    )
    box = (LEFT - 10, 130, RIGHT - LEFT + 20, 1310)
    draw_routes(canvas, found, box, request.theme.accent, 1.6)
    return canvas


CHARTS: dict[str, Callable[[Request], Canvas]] = {
    "monthly": monthly,
    "sports": sports,
    "cumulative": cumulative,
    "calendar": calendar,
    "rhythm": rhythm,
    "routes": routes,
}

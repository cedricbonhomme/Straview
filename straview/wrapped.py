"""Your year as a set of portrait slides, sized for stories (1080 x 1920)."""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from functools import cached_property

from . import stats
from .activity import Activity, decode_polyline
from .canvas import Canvas, NothingToDraw, number, plain, project, ticks
from .charts import MONTHS, draw_routes, level, recorded_routes

WIDTH, HEIGHT = 1080, 1920
MARGIN = 90
INNER = WIDTH - 2 * MARGIN

NIGHT, PAPER = "#15172b", "#f4f0e6"
CORAL, MARIGOLD, LILAC = "#ff6f4e", "#ffb930", "#cabaff"
MOSS, PLUM = "#173f33", "#431a42"
MINT, PINK, VIOLET = "#8fe0b4", "#ff9fc6", "#43259b"
GREENS = ("#e2ddcf", "#a9cfb4", "#66a883", "#2c7a58", "#123f2d")

EVEREST = 8849
MARATHON = 42.195
MONTH_NAMES = (
    "January February March April May June July August "
    "September October November December"
).split()


@dataclass(frozen=True)
class Year:
    """Everything the slides say about one year."""

    everything: list[Activity]
    end: date
    athlete: str
    source: str

    @property
    def number(self) -> int:
        return self.end.year

    @cached_property
    def activities(self) -> list[Activity]:
        return stats.in_year(self.everything, self.number)

    @cached_property
    def routes(self) -> list[list[tuple[float, float]]]:
        return recorded_routes(self.activities)

    @cached_property
    def active_days(self) -> int:
        return len({a.start.date() for a in self.activities})

    @property
    def period(self) -> str:
        if self.end == date(self.number, 12, 31):
            return f"January to December {self.number}"
        return f"1 January to {self.end.day} {MONTH_NAMES[self.end.month - 1]}"

    def total(self, metric: str) -> float:
        return stats.total(self.activities, metric)

    def change(self, metric: str) -> str | None:
        """Difference with last year over the same part of the year."""
        cutoff = (self.end.month, self.end.day)
        previous = stats.total(
            (
                a
                for a in stats.in_year(self.everything, self.number - 1)
                if (a.start.month, a.start.day) <= cutoff
            ),
            metric,
        )
        if not previous:
            return None
        percent = round((self.total(metric) / previous - 1) * 100)
        if percent == 0:
            return f"Level with {self.number - 1}"
        word = "more" if percent > 0 else "less"
        same = "" if cutoff == (12, 31) else " at the same date"
        return f"{abs(percent)}% {word} than {self.number - 1}{same}"


def day_label(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]}"


def duration(seconds: int) -> str:
    hours, minutes = divmod(round(seconds / 60), 60)
    return f"{hours} h {minutes:02} min" if hours else f"{minutes} min"


def counted(value: int, noun: str) -> str:
    """``counted(2, "route")`` is ``2 routes``."""
    plural = "activities" if noun == "activity" else noun + "s"
    return f"{value:,} {noun if value == 1 else plural}"


def _slide(year: Year, background: str, ink: str) -> Canvas:
    canvas = Canvas(WIDTH, HEIGHT, background)
    canvas.text(MARGIN, HEIGHT - 80, year.source, 26, ink)
    if year.athlete:
        room = INNER / 2
        x, y = WIDTH - MARGIN, HEIGHT - 80
        canvas.text(x, y, year.athlete, 26, ink, align="right", max_width=room)
    return canvas


def _headline(canvas: Canvas, ink: str, *lines: str) -> float:
    return canvas.paragraph(
        MARGIN - 4, 250, lines, 100, ink, weight="bold", max_width=INNER
    )


def cover(year: Year) -> Canvas:
    canvas = _slide(year, CORAL, NIGHT)
    if year.routes:
        longest = max(
            (a for a in year.activities if len(decode_polyline(a.polyline)) > 1),
            key=lambda a: a.distance,
        )
        route = decode_polyline(longest.polyline)
        canvas.line(project(route, MARGIN, 200, INNER, 860), PAPER, 14)
        caption = f"Your longest route: {number(longest.distance / 1000)} km"
        canvas.text(MARGIN, 150, caption, 34, NIGHT)
    canvas.text(MARGIN - 14, 1490, str(year.number), 390, NIGHT, "bold", max_width=INNER)
    canvas.text(MARGIN, 1620, "wrapped", 120, NIGHT, "bold")
    canvas.text(MARGIN, 1700, year.period, 38, NIGHT)
    return canvas


def totals(year: Year) -> Canvas:
    canvas = _slide(year, NIGHT, PAPER)
    hours = number(year.total("time"))
    canvas.text(MARGIN, 250, "You kept moving for", 56, PAPER, "semibold")
    canvas.text(MARGIN - 12, 580, hours, 340, MARIGOLD, "bold", max_width=INNER)
    canvas.text(MARGIN, 690, "hours", 100, PAPER, "bold")
    if change := year.change("time"):
        canvas.text(MARGIN, 765, change, 38, PAPER)

    distance, climb = year.total("distance"), year.total("elevation")
    rows = [
        (counted(len(year.activities), "activity"), f"on {counted(year.active_days, 'day')}")
    ]
    if distance >= 1:
        marathons = distance / MARATHON
        note = f"{number(marathons)} marathons end to end" if marathons >= 2 else ""
        rows.append((f"{number(distance)} km", note))
    if climb >= 1:
        everests = climb / EVEREST
        note = f"{number(everests)} times the height of Everest" if everests >= 1.1 else ""
        rows.append((f"{number(climb)} m climbed", note))
    for index, (value, note) in enumerate(rows):
        y = 1010 + index * 260
        canvas.rule(MARGIN, WIDTH - MARGIN, y - 110, "#4a4d6b", 2)
        canvas.text(MARGIN, y, value, 84, PAPER, "bold", max_width=INNER)
        canvas.text(MARGIN, y + 62, note, 38, PAPER)
    return canvas


def sports(year: Year) -> Canvas:
    canvas = _slide(year, MARIGOLD, NIGHT)
    ranked = stats.by_sport(year.activities, "time")
    whole = sum(value for _, value in ranked) or 1
    counts = dict(stats.by_sport(year.activities, "count"))
    y = _headline(canvas, NIGHT, ranked[0][0], "came first")
    share = f"{ranked[0][1] / whole:.0%} of your moving time"
    canvas.text(MARGIN, y + 80, share, 42, NIGHT)

    shown = ranked[:6]
    for index, (sport, hours) in enumerate(shown):
        top = 640 + index * 185
        canvas.text(MARGIN, top, sport, 48, NIGHT, "semibold", max_width=INNER - 260)
        amount = f"{number(hours)} h"
        canvas.text(WIDTH - MARGIN, top, amount, 48, NIGHT, "semibold", "right")
        width = max(6, hours / ranked[0][1] * INNER) if ranked[0][1] else 0
        canvas.bar(MARGIN, top + 22, width, 34, NIGHT)
        note = counted(int(counts[sport]), "activity")
        canvas.text(MARGIN, top + 98, note, 30, NIGHT)
    if rest := len(ranked) - len(shown):
        canvas.text(MARGIN, 1770, f"and {counted(rest, 'other sport')}", 34, NIGHT)
    return canvas


def months(year: Year) -> Canvas:
    canvas = _slide(year, MOSS, PAPER)
    values = stats.by_month(year.activities, "time")
    peak = values.index(max(values))
    y = _headline(canvas, PAPER, MONTH_NAMES[peak], "was your", "biggest month")
    note = f"{number(values[peak])} hours of moving time"
    canvas.text(MARGIN, y + 80, note, 42, PAPER)

    top, bottom, left = 850, 1620, MARGIN + 80
    marks = ticks(max(values), 3)
    for mark in marks:
        height = bottom - mark / marks[-1] * (bottom - top)
        canvas.rule(left, WIDTH - MARGIN, height, "#3f6a5c", 2)
        canvas.text(left - 20, height + 10, f"{mark:,g}", 30, PAPER, align="right")
    canvas.text(MARGIN, top - 50, "Hours per month", 30, PAPER)
    slot = (WIDTH - MARGIN - left) / 12
    for month, value in enumerate(values):
        center = left + slot * (month + 0.5)
        height = bottom - value / marks[-1] * (bottom - top)
        color = MINT if month == peak else "#5d9c84"
        canvas.column(center - 23, 46, bottom, height, color)
        canvas.text(center, bottom + 48, MONTHS[month][0], 32, PAPER, align="center")
    return canvas


def days(year: Year) -> Canvas:
    canvas = _slide(year, PAPER, NIGHT)
    y = _headline(canvas, NIGHT, *counted(year.active_days, "active day").rsplit(" ", 1))
    first, last = stats.longest_streak(year.activities)
    length = (last - first).days + 1
    if length > 1:
        note = f"Longest streak: {length} days, {day_label(first)} to {day_label(last)}"
        canvas.text(MARGIN, y + 80, note, 38, NIGHT, max_width=INNER)

    hours = stats.by_day(year.activities, "time")
    maximum = max(hours.values()) or 1
    pitch, gap = 37, 5
    column_step, row_step = (INNER + 41) / 3, 300
    for month in range(12):
        x = MARGIN + (month % 3) * column_step
        top = 580 + (month // 3) * row_step
        canvas.text(x, top - 18, MONTHS[month], 32, NIGHT, "semibold")
        offset, length = monthrange(year.number, month + 1)
        for day in range(length):
            row, column = divmod(day + offset, 7)
            current = date(year.number, month + 1, day + 1)
            if current > year.end:
                break
            value = hours.get(current, 0)
            color = GREENS[level(value, maximum, len(GREENS) - 1)]
            canvas.cell(x + column * pitch, top + row * pitch, pitch - gap, color, 6)
    x, y = MARGIN, 1770
    x += canvas.text(x, y, "Rest day", 28, NIGHT) + 16
    for color in GREENS:
        canvas.cell(x, y - 26, 32, color, 6)
        x += 37
    canvas.text(x + 11, y, duration(round(maximum * 3600)), 28, NIGHT)
    return canvas


_PARTS = {"Mornings": range(5, 12), "Afternoons": range(12, 17), "Evenings": range(17, 22)}


def rhythm(year: Year) -> Canvas:
    canvas = _slide(year, LILAC, NIGHT)
    counts = stats.by_weekday_and_hour(year.activities)
    hourly = [sum(row[hour] for row in counts) for hour in range(24)]
    weekly = [sum(row) for row in counts]
    parts = {name: sum(hourly[h] for h in hours) for name, hours in _PARTS.items()}
    parts["Nights"] = sum(hourly) - sum(parts.values())
    favourite = max(parts, key=parts.get)
    y = _headline(canvas, NIGHT, favourite, "are your time")
    share = f"{parts[favourite] / sum(hourly):.0%} of your activities started then"
    canvas.text(MARGIN, y + 80, share, 42, NIGHT)

    def panel(title: str, values: list[int], names: dict[int, str], bottom: int):
        canvas.text(MARGIN, bottom - 400, title, 34, NIGHT, "semibold")
        slot, peak = INNER / len(values), max(values)
        width = min(slot - 4, 64)
        for index, value in enumerate(values):
            center = MARGIN + slot * (index + 0.5)
            height = value / peak * 300
            canvas.column(center - width / 2, width, bottom, bottom - height, VIOLET)
            if value == peak and index == values.index(peak):
                label = str(value)
                canvas.text(
                    center, bottom - height - 14, label, 32, NIGHT, "semibold", "center"
                )
            if index in names:
                canvas.text(center, bottom + 44, names[index], 30, NIGHT, align="center")
        canvas.rule(MARGIN, WIDTH - MARGIN, bottom, NIGHT, 2)

    hours = {hour: str(hour) for hour in range(0, 24, 3)}
    panel("Activities by start hour", hourly, hours, 1080)
    names = dict(enumerate("Mon Tue Wed Thu Fri Sat Sun".split()))
    panel("Activities by weekday", weekly, names, 1650)
    return canvas


def records(year: Year) -> Canvas:
    canvas = _slide(year, PLUM, PAPER)
    _headline(canvas, PAPER, "The ones to", "remember")
    entries: list[tuple[str, Callable[[Activity], float], Callable[[Activity], str]]] = [
        ("Farthest", lambda a: a.distance, lambda a: f"{number(a.distance / 1000)} km"),
        ("Longest", lambda a: a.moving_time, lambda a: duration(a.moving_time)),
        ("Most climbing", lambda a: a.elevation, lambda a: f"{number(a.elevation)} m"),
        ("Most kudos", lambda a: a.kudos, lambda a: number(a.kudos)),
    ]
    y = 560
    for title, key, show in entries:
        best = max(year.activities, key=key)
        if not key(best):
            continue
        canvas.rule(MARGIN, WIDTH - MARGIN, y - 62, "#7a4a78", 2)
        canvas.text(MARGIN, y, title, 36, PAPER)
        canvas.text(MARGIN - 4, y + 118, show(best), 116, PINK, "bold", max_width=INNER)
        name = plain(best.name) or best.sport
        note = f"{day_label(best.start.date())}, {name}"
        canvas.text(MARGIN, y + 182, note, 36, PAPER, max_width=INNER)
        y += 310
    return canvas


def routes(year: Year) -> Canvas:
    canvas = _slide(year, NIGHT, PAPER)
    count = len(year.routes)
    _headline(canvas, PAPER, counted(count, "route"), "in one year")
    width = 3 if count > 60 else 5
    draw_routes(canvas, year.routes, (MARGIN - 20, 430, INNER + 40, 1330), CORAL, width)
    return canvas


def summary(year: Year) -> Canvas:
    canvas = _slide(year, CORAL, NIGHT)
    canvas.text(MARGIN - 8, 290, str(year.number), 220, NIGHT, "bold")
    canvas.text(MARGIN, 360, year.period, 38, NIGHT)
    tiles = [
        ("Hours", number(year.total("time"))),
        ("Kilometres", number(year.total("distance"))),
        ("Metres climbed", number(year.total("elevation"))),
        ("Activities", f"{len(year.activities):,}"),
        ("Active days", f"{year.active_days:,}"),
        ("Kudos", number(sum(a.kudos for a in year.activities))),
    ]
    for index, (label, value) in enumerate(tiles):
        x = MARGIN + (index % 2) * (INNER / 2 + 20)
        y = 580 + (index // 2) * 240
        canvas.text(x - 3, y, value, 110, NIGHT, "bold", max_width=INNER / 2 - 20)
        canvas.text(x, y + 54, label, 34, NIGHT)

    canvas.rule(MARGIN, WIDTH - MARGIN, 1220, NIGHT, 3)
    canvas.text(MARGIN, 1300, "Top sports by time", 34, NIGHT)
    for index, (sport, hours) in enumerate(stats.by_sport(year.activities, "time")[:4]):
        y = 1395 + index * 90
        canvas.text(MARGIN, y, sport, 60, NIGHT, "bold", max_width=INNER - 260)
        amount = f"{number(hours)} h"
        canvas.text(WIDTH - MARGIN, y, amount, 60, NIGHT, "bold", "right")
    return canvas


SLIDES: list[Callable[[Year], Canvas]] = [
    cover, totals, sports, months, days, rhythm, records, routes, summary,
]  # fmt: skip


def slides(year: Year) -> list[tuple[str, Canvas]]:
    """Render every slide that has something to show."""
    if not year.activities:
        raise NothingToDraw(f"No activities in {year.number}.")
    chosen = [s for s in SLIDES if s is not routes or year.routes]
    return [
        (f"{index:02}-{slide.__name__}", slide(year))
        for index, slide in enumerate(chosen, start=1)
    ]

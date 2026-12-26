"""Command line interface."""

from __future__ import annotations

import argparse
import csv
import getpass
import os
import sys
from datetime import date
from pathlib import Path

import requests

from . import stats
from .activity import Activity
from .auth import AuthError, Credentials
from .client import StravaClient, StravaError
from .config import activities_path, credentials_path
from .repeats import Route, find_routes, speed
from .store import Store

DEFAULT_PORT = 8721
ON_FOOT = {"Run", "Trail run", "Virtual run", "Walk", "Hike"}


class UsageError(Exception):
    """The command cannot run with the data or options given."""


def _load(args: argparse.Namespace) -> tuple[list[Activity], str]:
    """Return the selected activities and the athlete's name."""
    if args.demo:
        from .demo import demo_activities

        activities, athlete = demo_activities(_end(args.year or date.today().year)), ""
    else:
        store = Store(activities_path())
        if not store.raw:
            raise UsageError("No activities yet. Run `straview sync` first.")
        activities, athlete = store.activities(), store.athlete.get("firstname") or ""
    if args.exclude_private:
        activities = [a for a in activities if not a.private]
    if args.sport:
        wanted = {sport.lower() for sport in args.sport}
        known = {a.sport.lower(): a.sport for a in activities}
        if unknown := wanted - known.keys():
            raise UsageError(
                f"Unknown sport: {', '.join(sorted(unknown))}. "
                f"Yours are: {', '.join(sorted(known.values()))}."
            )
        activities = [a for a in activities if a.sport.lower() in wanted]
    if args.year is None:
        return activities, athlete
    if not stats.in_year(activities, args.year):
        raise UsageError(f"No matching activities in {args.year}.")
    return activities, athlete


def _end(year: int) -> date:
    """The last day of ``year`` that has already begun."""
    return min(date.today(), date(year, 12, 31))


def _source(args: argparse.Namespace) -> str:
    return "Sample data" if args.demo else "Data from Strava"


def auth(args: argparse.Namespace) -> None:
    print(
        "Create an API application at https://www.strava.com/settings/api\n"
        "with the Authorization Callback Domain set to: localhost\n"
    )
    client_id = os.environ.get("STRAVA_CLIENT_ID") or input("Client ID: ").strip()
    secret = (
        os.environ.get("STRAVA_CLIENT_SECRET")
        or getpass.getpass("Client secret (hidden): ").strip()
    )
    credentials = Credentials(credentials_path())
    athlete = credentials.login(client_id, secret, args.port, not args.no_browser)
    print(f"Logged in as {athlete.get('firstname') or 'athlete'}.")
    print("Next: straview sync")


def sync(args: argparse.Namespace) -> None:
    store = Store(activities_path())
    fetched = store.sync(StravaClient(), full=args.full)
    print(f"Fetched {fetched} activities, {len(store.raw)} stored in {store.path}")


def show_stats(args: argparse.Namespace) -> None:
    activities, _ = _load(args)
    current = stats.in_year(activities, args.year)
    row = "{:<24}{:>12}{:>12}{:>12}{:>12}"
    print(row.format(str(args.year), "Activities", "Km", "Hours", "Climb (m)"))
    for sport, _ in stats.by_sport(current, "time"):
        chosen = [a for a in current if a.sport == sport]
        print(row.format(sport, *_totals(chosen)))
    print(row.format("Total", *_totals(current)))


def _totals(activities: list[Activity]) -> list[str]:
    metrics = ("count", "distance", "time", "elevation")
    return [f"{stats.total(activities, metric):,.0f}" for metric in metrics]


def repeats(args: argparse.Namespace) -> None:
    activities, _ = _load(args)
    if args.year is not None:
        activities = stats.in_year(activities, args.year)
    routes = find_routes(activities, args.min)
    if not routes:
        raise UsageError(f"No route done at least {args.min} times.")
    if args.route is None:
        _list_routes(routes)
    elif 1 <= args.route <= len(routes):
        _show_route(args.route, routes[args.route - 1])
    else:
        raise UsageError(f"No route {args.route}: they go from 1 to {len(routes)}.")


def _list_routes(routes: list[Route]) -> None:
    row = "{:>3}  {:<20}{:>6}{:>8}{:>11}  {:<24}{:<24}"
    print(row.format("#", "Sport", "Times", "Km", "Climb (m)", "Fastest", "Latest").rstrip())
    for number, route in enumerate(routes, start=1):
        fastest, latest = (
            f"{_speed_label(a)} {a.start.date()}" for a in (route.fastest, route.latest)
        )
        climb = sorted(a.elevation for a in route.activities)[len(route.activities) // 2]
        print(
            row.format(
                number, route.sport[:19], len(route.activities),
                f"{route.distance / 1000:.1f}", f"{climb:,.0f}", fastest, latest,
            ).rstrip()
        )  # fmt: skip
    print("\nAdd a number, with the same options, to see every time you did that route.")


def _show_route(number: int, route: Route) -> None:
    times = len(route.activities)
    print(f"Route {number}: {route.sport}, {route.distance / 1000:.1f} km, {times} times\n")
    row = "{:<12}{:>8}{:>10}{:>12}{:>10}  {}"
    print(row.format("Date", "Km", "Time", "Speed", "Slower", "Name"))
    best = speed(route.fastest)
    for activity in route.activities:
        slower = f"{(1 - speed(activity) / best) * 100:.0f}%" if speed(activity) else ""
        minutes, seconds = divmod(activity.moving_time, 60)
        print(
            row.format(
                str(activity.start.date()), f"{activity.distance / 1000:.1f}",
                f"{minutes // 60}:{minutes % 60:02}:{seconds:02}", _speed_label(activity),
                "fastest" if activity is route.fastest else slower, activity.name,
            )
        )  # fmt: skip


def _speed_label(activity: Activity) -> str:
    """Pace on foot, speed otherwise."""
    if not speed(activity):
        return "-"
    if activity.sport in ON_FOOT:
        minutes, seconds = divmod(round(1000 / speed(activity)), 60)
        return f"{minutes}:{seconds:02} /km"
    return f"{speed(activity) * 3.6:.1f} km/h"


def export(args: argparse.Namespace) -> None:
    activities, _ = _load(args)
    columns = (
        "id", "start", "sport", "name", "distance", "moving_time", "elevation", "kudos",
    )  # fmt: skip
    with open(args.file, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        for activity in stats.in_year(activities, args.year):
            writer.writerow(getattr(activity, column) for column in columns)
    print(args.file)


def chart(args: argparse.Namespace) -> None:
    from .canvas import NothingToDraw
    from .charts import CHARTS, THEMES, Request

    activities, _ = _load(args)
    request = Request(
        activities=activities,
        year=args.year,
        end=_end(args.year),
        metric=args.metric,
        theme=THEMES[args.theme],
        source=_source(args),
    )
    everything = args.name == "all"
    for name in CHARTS if everything else [args.name]:
        try:
            canvas = CHARTS[name](request)
        except NothingToDraw as error:
            if not everything:
                raise UsageError(str(error)) from error
            print(f"Skipped {name}: {error}", file=sys.stderr)
            continue
        for extension in args.format:
            path = args.output / f"{args.year}-{name}.{extension}"
            print(canvas.save(path, scale=2))


def wrapped(args: argparse.Namespace) -> None:
    from .wrapped import Year, slides

    activities, athlete = _load(args)
    year = Year(activities, _end(args.year), athlete, _source(args))
    for name, canvas in slides(year):
        for extension in args.format:
            path = args.output / f"wrapped-{args.year}" / f"{name}.{extension}"
            print(canvas.save(path))


def _formats(text: str) -> list[str]:
    from .canvas import FORMATS

    formats = text.lower().split(",")
    if unknown := set(formats) - set(FORMATS):
        raise argparse.ArgumentTypeError(
            f"unknown format {', '.join(sorted(unknown))} (choose from {', '.join(FORMATS)})"
        )
    return formats


def _parser() -> argparse.ArgumentParser:
    filters = argparse.ArgumentParser(add_help=False)
    filters.add_argument(
        "--sport", action="append", help="only this sport, e.g. 'Trail run' (repeatable)"
    )
    filters.add_argument(
        "--exclude-private", action="store_true", help="leave out 'Only Me' activities"
    )
    filters.add_argument(
        "--demo", action="store_true", help="use made-up activities instead of yours"
    )
    selection = argparse.ArgumentParser(add_help=False, parents=[filters])
    selection.add_argument("--year", type=int, default=date.today().year)
    images = argparse.ArgumentParser(add_help=False)
    images.add_argument(
        "--format", type=_formats, default=["png"], help="comma-separated: png,svg,pdf"
    )
    images.add_argument("--output", type=Path, default=Path("output"), metavar="DIR")

    parser = argparse.ArgumentParser(prog="straview", description=__doc__)
    commands = parser.add_subparsers(required=True, metavar="command")

    command = commands.add_parser("auth", help="log in to Strava")
    command.add_argument("--port", type=int, default=DEFAULT_PORT)
    command.add_argument("--no-browser", action="store_true", help="only print the URL")
    command.set_defaults(run=auth)

    command = commands.add_parser("sync", help="download new activities")
    command.add_argument(
        "--full", action="store_true", help="download everything again"
    )
    command.set_defaults(run=sync)

    command = commands.add_parser(
        "stats", parents=[selection], help="print the year's totals"
    )
    command.set_defaults(run=show_stats)

    command = commands.add_parser(
        "repeats", parents=[filters], help="find the routes you did several times"
    )
    command.add_argument(
        "route", type=int, nargs="?", help="number of a route in the list, for its details"
    )
    command.add_argument("--year", type=int, help="only this year (default: all of them)")
    command.add_argument(
        "--min", type=int, default=2, metavar="TIMES", help="at least this often (default: 2)"
    )
    command.set_defaults(run=repeats)

    command = commands.add_parser(
        "export", parents=[selection], help="write the year's activities to CSV"
    )
    command.add_argument("file", type=Path)
    command.set_defaults(run=export)

    command = commands.add_parser(
        "chart", parents=[selection, images], help="draw one chart, or all of them"
    )
    names = ["all", "monthly", "sports", "cumulative", "calendar", "rhythm", "routes"]
    command.add_argument("name", choices=names)
    command.add_argument("--metric", choices=list(stats.METRICS), default="distance")
    command.add_argument("--theme", choices=["light", "dark"], default="light")
    command.set_defaults(run=chart)

    command = commands.add_parser(
        "wrapped", parents=[selection, images], help="draw your year as story slides"
    )
    command.set_defaults(run=wrapped)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        args.run(args)
    except (AuthError, StravaError, UsageError, requests.RequestException) as error:
        print(f"straview: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0

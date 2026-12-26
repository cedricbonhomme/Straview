from __future__ import annotations

import json
import re
import stat
import threading
import time
import urllib.request
from datetime import date, datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from straview import auth, cli, client, stats
from straview.activity import Activity, decode_polyline, sport_label
from straview.auth import AuthError, Credentials
from straview.canvas import plain, ticks
from straview.charts import CHARTS, THEMES, Request
from straview.client import StravaClient, StravaError
from straview.demo import demo_activities, encode_polyline
from straview.repeats import find_routes
from straview.store import Store
from straview.wrapped import Year, slides


def make(day="2026-05-01", hour=8, **changes):
    values = {
        "id": 1, "name": "Run", "sport": "Run",
        "start": datetime.fromisoformat(f"{day}T{hour:02}:00:00"),
        "distance": 10_000.0, "moving_time": 3600, "elevation": 100.0,
        "kudos": 3, "private": False, "polyline": "",
    }  # fmt: skip
    return Activity(**values | changes)


def raw(identifier, day, **changes):
    stamp = f"{day}T08:00:00Z"
    return {"id": identifier, "start_date": stamp, "start_date_local": stamp} | changes


class Response:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self.body, self.headers = status, body, headers or {}
        self.ok, self.text = status < 400, json.dumps(body)

    def json(self):
        return self.body

    def raise_for_status(self):
        assert self.ok


class FakeCredentials:
    refreshes = 0

    def access_token(self, force_refresh=False):
        self.refreshes += force_refresh
        return "token"


@pytest.fixture
def api(monkeypatch):
    """A client answering from a queue of responses, without real sleeping."""
    instance = StravaClient(FakeCredentials())
    instance.queue, instance.calls, instance.naps = [], [], []

    def get(url, params, headers, timeout):
        instance.calls.append((url, params))
        return instance.queue.pop(0)

    monkeypatch.setattr(instance.session, "get", get)
    monkeypatch.setattr(client.time, "sleep", instance.naps.append)
    return instance


def test_activities_continue_past_a_short_page(api):
    api.queue = [Response(body=[{"id": 1}]), Response(body=[{"id": 2}]), Response(body=[])]
    assert [a["id"] for a in api.activities(after=5)] == [1, 2]
    assert [params["page"] for _, params in api.calls] == [1, 2, 3]
    assert all(params["after"] == 5 for _, params in api.calls)


def test_short_rate_limit_waits_and_daily_limit_fails(api):
    headers = {"X-ReadRateLimit-Limit": "100,1000", "X-ReadRateLimit-Usage": "101,400"}
    api.queue = [Response(429, {}, headers), Response(body={"id": 1})]
    assert api.athlete() == {"id": 1}
    assert 0 < api.naps[0] <= client.RATE_WINDOW + 5

    headers["X-ReadRateLimit-Usage"] = "20,1000"
    api.queue = [Response(429, {}, headers)]
    with pytest.raises(StravaError, match="Daily"):
        api.athlete()


def test_unauthorized_refreshes_once(api):
    api.queue = [Response(401), Response(401)]
    with pytest.raises(StravaError, match="401"):
        api.athlete()
    assert api.credentials.refreshes == 1


def test_expired_token_is_refreshed_and_saved_privately(tmp_path, monkeypatch):
    path = tmp_path / "config" / "credentials.json"
    credentials = Credentials(path)
    credentials.data = {
        "client_id": "1", "client_secret": "s", "access_token": "old",
        "refresh_token": "r1", "expires_at": 0,
    }  # fmt: skip
    new = {"access_token": "new", "refresh_token": "r2", "expires_at": time.time() + 9999}
    monkeypatch.setattr(auth.requests, "post", lambda *a, **k: Response(body=new))
    assert credentials.access_token() == "new"
    assert Credentials(path).data["refresh_token"] == "r2"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({}, None),
        ({"state": "forged"}, "did not match"),
        ({"scope": "read"}, "not granted"),
    ],
)
def test_login_flow(tmp_path, monkeypatch, changes, error):
    """The whole flow, with the test standing in for the browser."""
    tokens = {
        "access_token": "a", "refresh_token": "r", "expires_at": 9e9,
        "athlete": {"firstname": "Ada"},
    }  # fmt: skip
    monkeypatch.setattr(auth.requests, "post", lambda *a, **k: Response(body=tokens))

    def browser(url):
        query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        answer = {"state": query["state"], "code": "c", "scope": query["scope"]} | changes
        target = f"{query['redirect_uri']}?{auth.urlencode(answer)}"
        target = target.replace("localhost", "127.0.0.1")
        threading.Thread(target=lambda: urllib.request.urlopen(target).read()).start()

    monkeypatch.setattr(auth.webbrowser, "open", browser)
    credentials = Credentials(tmp_path / "credentials.json")
    if error:
        with pytest.raises(AuthError, match=error):
            credentials.login("1", "s", 18721)
        assert not credentials.path.exists()
    else:
        assert credentials.login("1", "s", 18721) == {"firstname": "Ada"}
        assert credentials.access_token() == "a"


class FakeStrava:
    def __init__(self, activities):
        self.list = activities

    def athlete(self):
        return {"firstname": "Ada"}

    def activities(self, after=None):
        self.after = after
        return iter(self.list)


def test_sync_keeps_old_and_applies_recent_edits_and_deletions(tmp_path):
    store = Store(tmp_path / "activities.json")
    store.sync(
        FakeStrava([raw(1, "2025-01-01"), raw(2, "2026-06-01"), raw(3, "2026-06-10")])
    )
    remote = FakeStrava([raw(3, "2026-06-10", name="Renamed"), raw(4, "2026-06-11")])
    Store(store.path).sync(remote)
    assert remote.after is not None
    result = Store(store.path)
    assert [a["id"] for a in result.raw] == [1, 3, 4]
    assert result.raw[1]["name"] == "Renamed"
    assert result.athlete == {"firstname": "Ada"}


def test_from_api_uses_local_time_and_tolerates_missing_fields():
    activity = Activity.from_api(
        {
            "id": 1,
            "sport_type": "MountainBikeRide",
            "start_date_local": "2026-01-01T00:30:00Z",
            "map": None,
            "visibility": "only_me",
        }
    )
    assert activity.start == datetime(2026, 1, 1, 0, 30)
    assert activity.sport == "Mountain bike ride"
    assert activity.private and activity.distance == 0 and activity.polyline == ""


def test_sport_label():
    assert sport_label("EBikeRide") == "E-bike ride"
    assert sport_label("Run") == "Run"


def test_polyline_decodes_the_reference_example():
    points = [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]
    encoded = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
    assert decode_polyline(encoded) == points
    assert encode_polyline(points) == encoded


def test_longest_streak_counts_days_once_and_crosses_months():
    days = ["2026-01-05", "2026-01-30", "2026-01-31", "2026-01-31", "2026-02-01"]
    found = stats.longest_streak([make(day) for day in days])
    assert found == (date(2026, 1, 30), date(2026, 2, 1))
    assert stats.longest_streak([]) is None


def test_cumulative_ends_on_the_given_day():
    values = stats.cumulative([make("2026-01-02")], "distance", date(2026, 1, 3))
    assert values == [0, 10, 10]


def test_change_compares_the_same_part_of_both_years():
    history = [make("2025-03-01"), make("2025-12-30"), make("2026-03-01"), make("2026-04-01")]
    year = Year(history, date(2026, 6, 30), "", "")
    assert year.change("time") == "100% more than 2025 at the same date"


@pytest.mark.parametrize("maximum", [0, 0.3, 1, 7, 99, 100, 101, 53_535])
def test_ticks_cover_the_maximum(maximum):
    values = ticks(maximum)
    assert values[0] == 0 and values[-1] >= maximum and len(values) <= 6


def test_plain_drops_emoji_only():
    assert plain("Été à vélo 🚴\u200d♂️ $5 & 10$") == "Été à vélo $5 & 10$"


CASES = {
    "demo": demo_activities(date(2026, 12, 23)),
    "one indoor session": [make(distance=0.0, elevation=0.0, kudos=0, moving_time=0)],
    "awkward text": [
        make(name="$x_1 🚴 " + "very long name " * 20, sport="Velomobile " * 8),
        make("2026-05-02", distance=9e9, elevation=9e8, moving_time=2_500_000),
    ],
    "motionless route": [make(polyline=encode_polyline([(1.0, 2.0), (1.0, 2.0)]))],
}


@pytest.mark.parametrize("case", CASES)
def test_slides_keep_text_inside_the_picture(case):
    year = Year(CASES[case], date(2026, 12, 23), "Ada", "Sample data")
    for name, canvas in slides(year):
        for item in canvas.axes.texts:
            box = item.get_window_extent(canvas._renderer)
            assert box.x0 >= 60 and box.x1 <= canvas.width - 60, (name, item.get_text())
            assert not re.search(r"daies|\b1 (days|activities|routes)\b", item.get_text())


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("metric", stats.METRICS)
def test_every_chart_draws_every_metric(metric, theme):
    request = Request(CASES["demo"], 2026, date(2026, 12, 23), metric, THEMES[theme], "")
    for draw in CHARTS.values():
        draw(request)


def test_cli_writes_all_formats(tmp_path, capsys):
    options = ["--demo", "--year", "2025", "--output", str(tmp_path)]
    assert cli.main(["chart", "monthly", "--format", "png,svg,pdf", *options]) == 0
    assert (tmp_path / "2025-monthly.png").read_bytes().startswith(b"\x89PNG")
    assert b"<svg" in (tmp_path / "2025-monthly.svg").read_bytes()
    assert (tmp_path / "2025-monthly.pdf").read_bytes().startswith(b"%PDF")
    assert cli.main(["wrapped", *options]) == 0
    assert len(list((tmp_path / "wrapped-2025").glob("*.png"))) == 9


def test_cli_explains_missing_data(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert cli.main(["wrapped"]) == 1
    assert "straview sync" in capsys.readouterr().err
    assert cli.main(["sync"]) == 1
    assert "straview auth" in capsys.readouterr().err
    assert cli.main(["stats", "--demo", "--sport", "Curling"]) == 1
    assert "Trail run" in capsys.readouterr().err


def path(*corners, shift=0.0, steps=20):
    """A polyline through corners in kilometres, moved north by some metres."""
    points = []
    for (x0, y0), (x1, y1) in zip(corners, corners[1:]):
        for step in range(steps):
            x, y = x0 + (x1 - x0) * step / steps, y0 + (y1 - y0) * step / steps
            points.append((49.5 + (y * 1000 + shift) / 111_195, 6 + x / 72.2))
    return encode_polyline(points)


SQUARE = [(0, 0), (2, 0), (2, 2), (0, 2), (0, 0)]


def times_together(*polylines, **changes):
    days = [make(f"2026-05-{i:02}", id=i, polyline=p) for i, p in enumerate(polylines, 1)]
    return [[a.id for a in route.activities] for route in find_routes(days, **changes)]


def test_same_route_despite_gps_errors_and_sampling():
    # On both sides of 49.5 degrees north, with other points along the way.
    south, north = path(*SQUARE, shift=-15), path(*SQUARE, shift=15, steps=7)
    assert times_together(south, north) == [[1, 2]]


@pytest.mark.parametrize(
    "other",
    [
        path(*SQUARE[::-1]),  # the other way round
        path(*SQUARE, *SQUARE[1:]),  # two laps
        path(*SQUARE, shift=300),  # a parallel street
        path((0, 0), (2, 0), (2, 2), (1, 2), (1, 1), (0, 1), (0, 0)),  # as long, elsewhere
        "",  # indoors
        encode_polyline([(49.5, 6.0), (49.5, 6.0)]),  # motionless
    ],
)
def test_different_routes_are_told_apart(other):
    assert times_together(path(*SQUARE), other) == []


def test_routes_are_sorted_and_need_the_same_sport():
    line = path((0, 0), (5, 0))
    days = [line, path(*SQUARE), line, path(*SQUARE), line]
    assert times_together(*days) == [[1, 3, 5], [2, 4]]
    assert times_together(*days, minimum=3) == [[1, 3, 5]]
    run, ride = make(polyline=line), make(polyline=line, sport="Ride")
    assert find_routes([run, ride]) == []


def test_fastest_is_by_speed_and_ignores_missing_times():
    line = path((0, 0), (5, 0))
    activities = [
        make("2026-05-01", polyline=line, distance=5000.0, moving_time=1500),
        make("2026-05-02", polyline=line, distance=5200.0, moving_time=1520),
        make("2026-05-03", polyline=line, distance=5000.0, moving_time=0),
    ]
    [route] = find_routes(reversed(activities))
    assert route.fastest is activities[1] and route.latest is activities[2]


def test_cli_lists_and_details_repeats(capsys):
    assert cli.main(["repeats", "--demo"]) == 0
    listed = capsys.readouterr().out
    assert "/km" in listed and "Run" in listed
    assert cli.main(["repeats", "1", "--demo", "--sport", "Run"]) == 0
    assert capsys.readouterr().out.count(" fastest ") == 1
    assert cli.main(["repeats", "99", "--demo"]) == 1
    assert "from 1 to" in capsys.readouterr().err
    assert cli.main(["repeats", "--demo", "--min", "9999"]) == 1

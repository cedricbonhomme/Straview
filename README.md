# Straview

Fetch your Strava data, chart it, and generate your year wrapped.

**Demo:** <https://www.cedricbonhomme.org/sport/>, a section of my website built
on Straview's Python API and updated with
[one script](https://git.sr.ht/~cedric/cedricbonhomme.org/tree/master/item/scripts/sport.py).

## Install

Straview is [on PyPI](https://pypi.org/project/straview/) and needs Python 3.11
or later:

```sh
pipx install straview   # the `straview` command
# or
pip install straview    # in a virtual environment, to use it from Python
```

Try it without a Strava account, on made-up activities:

```sh
straview wrapped --demo
```

## Connect to Strava

1. Create an application at <https://www.strava.com/settings/api>, with
   `localhost` as the *Authorization Callback Domain*. Strava requires a paid
   subscription to create one.
2. Run `straview auth` and enter the client ID and secret. Your browser opens
   for you to approve read-only access.
3. Run `straview sync` to download your activities.

Later syncs fetch new activities and re-read the last 30 days before your latest
one, to pick up edits, deletions and kudos. Use `straview sync --full` to
download everything again, for example after editing an older activity.

## Your year wrapped

```sh
straview wrapped                          # current year, PNG
straview wrapped --year 2025 --format png,svg
```

This writes up to nine 1080 × 1920 slides to `output/wrapped-2026/`: cover,
totals, sports, months, active days, start times, records, routes and a summary.

**Before you share them:** Straview reads all your activities, including "Only
Me" ones. Add `--exclude-private` to leave those out; activities visible to
followers only are kept. Routes are drawn as shapes without a map or
coordinates. Strava sends them already cut by your privacy zones, but only at
their beginning and end: a route that passes by your home in between still shows
it. The full positions, which `client.streams()` can return, are not cut.

## Charts

```sh
straview chart all
straview chart monthly --metric elevation --format svg
straview chart cumulative --metric time --sport Run --sport "Trail run" --theme dark
```

| Chart | Shows |
|---|---|
| `monthly` | Totals per month |
| `sports` | Totals per sport |
| `cumulative` | Running total against up to three previous years |
| `calendar` | Every day of the year |
| `rhythm` | Start times by weekday and hour |
| `routes` | The shape of every GPS route |

Metrics are `distance`, `time`, `elevation` and `count`; `rhythm` and `routes`
ignore them. Formats are `png`, `svg`, `pdf`, `jpg` and `webp`.

`straview stats` prints the year's totals, and `straview export 2026.csv` writes
its activities to CSV (metres and seconds). `--year`, `--sport` and
`--exclude-private` work with these too.

## Routes you repeat

```sh
straview repeats                 # routes done at least twice, over all the years
straview repeats 1               # every time you did the first one
straview repeats --sport Run --year 2026 --min 5
```

The list gives your fastest and latest time on each route. Two activities are on
the same route when they are of the same sport and at least 90% of their paths
are within 60 metres of each other, in the same direction, with lengths that
differ by 5% at most. A longer detour makes it another route. Activities without
GPS are ignored.

## From Python

```python
from straview import StravaClient

client = StravaClient()  # uses the login from `straview auth`
for activity in client.activities():
    print(activity["name"], activity["distance"])

detail = client.activity(1234567890)
streams = client.streams(1234567890, keys=("time", "heartrate"))
gear = client.get("/gear/b1234567")  # any other GET endpoint your access allows
```

Routes can be found in any list of activities:

```python
from straview import find_routes
from straview.config import activities_path
from straview.store import Store

for route in find_routes(Store(activities_path()).activities()):
    print(route.sport, len(route.activities), route.fastest.start)
```

The client refreshes tokens, waits when the 15-minute rate limit is reached, and
stops with an error when the daily one is.

## Files and settings

| What | Where |
|---|---|
| Client secret and tokens | `~/.config/straview/credentials.json` |
| Activities | `~/.local/share/straview/activities.json` |

Both are readable by you only, and `XDG_CONFIG_HOME` and `XDG_DATA_HOME` are
respected.

- `STRAVA_CLIENT_ID` and `STRAVA_CLIENT_SECRET` replace the `auth` prompts.
- `STRAVA_API_BASE_URL` changes the API address. Strava is moving it to
  `https://api-v3.strava.com`, available from 4 January 2027.

## Development

```sh
git clone https://github.com/cedricbonhomme/Straview.git
cd Straview
poetry install          # then prefix commands with `poetry run`
poetry run pytest
```

## License

Copyright (C) 2026 Cédric Bonhomme

Straview is free software, licensed under the
[GNU General Public License, version 3](https://github.com/cedricbonhomme/Straview/blob/main/LICENSE).

# GridCast

GridCast forecasts tomorrow's hourly electricity demand for New York.

Every morning at 10:00, a grid planner needs to know how much power the next day will use. GridCast answers with one number per hour, using past demand, weather forecasts and the calendar.

**Status:** early development. Hourly demand can be downloaded and checked. Weather data comes next.

## Data

| Source | Used for |
|---|---|
| [EIA-930](https://www.eia.gov/electricity/gridmonitor/) | Hourly electricity demand |
| [Open-Meteo](https://open-meteo.com/) (CC BY 4.0) | Weather forecasts as they were made at the time |

## Get started

You need [uv](https://docs.astral.sh/uv/) and `make`.

```bash
make setup   # install Python packages and git hooks
make data    # download demand data and check it (about 270 MB)
make check   # run lint and tests, the same as CI
make help    # list all commands
```

## Decisions

Short notes on why things are built this way are in [`docs/adr/`](docs/adr/).

"""Downloads and cleans demand and weather."""

from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path

import httpx
import pandas as pd

from gridcast.adapters import nyiso
from gridcast.adapters.ewz import download_city_use, read_city_use
from gridcast.adapters.weather import COLUMNS, FEWER_COLUMNS, download_weather, read_weather
from gridcast.config import WEATHER_TABLES, Config, Point, WeatherChoice
from gridcast.core.calendar import hours_in_days
from gridcast.core.demand import clean_demand, clean_recent_demand
from gridcast.core.weather import choose_newest, clean_weather

# The folder of the main weather point. The other folders are named after their point.
MAIN = "main"


def open_client() -> httpx.Client:
    """The sources can be slow, and a failed connection is worth a few more tries."""
    transport = httpx.HTTPTransport(retries=3)
    return httpx.Client(transport=transport, timeout=60, follow_redirects=True)


def load_demand(client: httpx.Client, config: Config) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    """Download demand and clean it. Also return the grid operator's forecast, if there is one."""
    settings = config.demand
    limits = settings.plausible_mwh
    first, last = settings.period.start, settings.period.end
    raw, operator = _read_source(client, config, first, last, allow_saved=False)
    demand = clean_demand(
        raw,
        hours=hours_in_days(first, last, config.timezone),
        min_mwh=limits.min,
        max_mwh=limits.max,
        max_missing_share=settings.max_missing_share,
    )
    return demand, operator


def _read_source(
    client: httpx.Client, config: Config, first: date, last: date, allow_saved: bool
) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    """Get raw demand from the source of this region, and the operator's forecast if it has one."""
    settings = config.demand
    folder = config.paths.raw / settings.source
    if settings.source == "ewz":
        return read_city_use(download_city_use(client, folder, allow_saved)), None

    demand_files, operator_files = (
        nyiso.download_months(client, folder, kind, first, last, allow_saved)
        for kind in (nyiso.DEMAND, nyiso.OPERATOR_FORECAST)
    )
    demand = nyiso.read_demand(demand_files, settings.zones)
    operator = nyiso.read_operator_forecast(operator_files, config.timezone)
    limits = settings.plausible_mwh
    known = operator["operator_mwh"].between(limits.min, limits.max)
    wanted = operator["time"].isin(hours_in_days(first, last, config.timezone))
    return demand, operator[known & wanted]


def load_weather(client: httpx.Client, config: Config) -> dict[WeatherChoice, pd.DataFrame]:
    """Download and clean the weather forecasts for training, one table for each choice."""
    settings = config.weather
    hours = hours_in_days(settings.period.start, settings.period.end, config.timezone)
    first_day = hours_in_days(settings.complete_from, settings.complete_from, config.timezone)
    paths = _download_points(client, config, hours)
    return {
        choice: _read_points(paths, config.with_weather(choice), hours, first_day[0])
        for choice in WEATHER_TABLES
    }


def _download_points(
    client: httpx.Client, config: Config, hours: pd.DatetimeIndex
) -> dict[str, Path]:
    """Download the weather of the main point and of every other point of a region."""
    settings = config.weather

    def download(name: str, point: Point, columns: Mapping[str, str]) -> Path:
        return download_weather(
            client,
            config.raw_weather / name,
            latitude=point.latitude,
            longitude=point.longitude,
            model=settings.model,
            # The last local day ends on the next UTC day.
            first=hours[0].date(),
            last=hours[-1].date(),
            columns=columns,
        )

    others = settings.other_points.items()
    return {
        MAIN: download(MAIN, settings, COLUMNS),
        **{name: download(name, point, FEWER_COLUMNS) for name, point in others},
    }


def _read_points(
    paths: Mapping[str, Path], config: Config, hours: pd.DatetimeIndex, complete_from: pd.Timestamp
) -> pd.DataFrame:
    """Put all points side by side in one clean table, with the forecasts the settings ask for."""
    settings = config.weather

    def read(days_before: int) -> pd.DataFrame:
        weather = read_weather(paths[MAIN], days_before=days_before)
        for name in settings.other_points:
            other = read_weather(paths[name], FEWER_COLUMNS, days_before=days_before)
            other = other.set_index("time").add_suffix(f"_{name}")
            weather = weather.merge(other, on="time", how="left", validate="one_to_one")
        return weather

    weather = read(days_before=2)
    # A problem in the newer values must not stop a model that does not use them.
    if settings.forecasts == "newest":
        weather = choose_newest(
            weather, read(days_before=1), config.timezone, settings.published_after_hours
        )
    return clean_weather(
        weather, hours, complete_from, settings.max_missing_share, settings.other_points
    )


def load_recent_demand(
    client: httpx.Client, config: Config, first: date, last: date
) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    """The same as `load_demand` for the newest days. Late hours are missing values."""
    limits = config.demand.plausible_mwh
    raw, operator = _read_source(client, config, first, last, allow_saved=True)
    hours = hours_in_days(first, last, config.timezone)
    return clean_recent_demand(raw, hours, limits.min, limits.max), operator


def load_recent_weather(
    client: httpx.Client, config: Config, first: date, last: date
) -> pd.DataFrame:
    """Download the weather forecasts for the given days and the day before them."""
    hours = hours_in_days(first - timedelta(days=1), last, config.timezone)
    paths = _download_points(client, config, hours)
    return _read_points(paths, config, hours, complete_from=hours[0])

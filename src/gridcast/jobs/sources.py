"""Downloads and cleans demand and weather."""

from datetime import date, timedelta

import httpx
import pandas as pd

from gridcast.adapters.eia import download_demand, read_demand, read_operator_forecast
from gridcast.adapters.weather import download_weather, read_weather
from gridcast.config import Config
from gridcast.core.calendar import hours_in_days
from gridcast.core.demand import clean_demand, clean_recent_demand
from gridcast.core.weather import clean_weather


def open_client() -> httpx.Client:
    """The sources can be slow, and a failed connection is worth a few more tries."""
    transport = httpx.HTTPTransport(retries=3)
    return httpx.Client(transport=transport, timeout=60, follow_redirects=True)


def load_demand(client: httpx.Client, config: Config) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Download demand and clean it. Also return the grid operator's forecast."""
    settings = config.demand
    first, last = settings.period.start, settings.period.end
    paths = download_demand(client, config.paths.raw / "eia", settings.region, first, last)
    operator = read_operator_forecast(paths, settings.region)
    plausible = settings.plausible_mwh
    known = operator["operator_mwh"].between(plausible.min, plausible.max)
    hours = hours_in_days(first, last, config.timezone)

    demand = clean_demand(
        read_demand(paths, settings.region),
        hours=hours,
        min_mwh=plausible.min,
        max_mwh=plausible.max,
        max_missing_share=settings.max_missing_share,
    )
    return demand, operator[known & operator["time"].isin(hours)]


def load_weather(client: httpx.Client, config: Config) -> pd.DataFrame:
    """Download and clean weather forecasts."""
    settings = config.weather
    hours = hours_in_days(settings.period.start, settings.period.end, config.timezone)
    path = download_weather(
        client,
        config.raw_weather,
        latitude=settings.latitude,
        longitude=settings.longitude,
        model=settings.model,
        # The last local day ends on the next UTC day.
        first=hours[0].date(),
        last=hours[-1].date(),
    )
    complete_from = hours_in_days(settings.complete_from, settings.complete_from, config.timezone)[
        0
    ]
    return clean_weather(read_weather(path), hours, complete_from, settings.max_missing_share)


def load_recent_demand(
    client: httpx.Client, config: Config, first: date, last: date
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Download the newest demand and the operator's forecast. Late hours are missing values."""
    settings = config.demand
    limits = settings.plausible_mwh
    hours = hours_in_days(first, last, config.timezone)
    folder = config.paths.raw / "eia"
    paths = download_demand(client, folder, settings.region, first, last, allow_saved=True)
    demand = clean_recent_demand(read_demand(paths, settings.region), hours, limits.min, limits.max)
    operator = read_operator_forecast(paths, settings.region)
    known = operator["operator_mwh"].between(limits.min, limits.max)
    return demand, operator[known & operator["time"].isin(hours)]


def load_recent_weather(
    client: httpx.Client, config: Config, first: date, last: date
) -> pd.DataFrame:
    """Download the weather forecasts for the given days and the day before them."""
    hours = hours_in_days(first - timedelta(days=1), last, config.timezone)
    settings = config.weather
    path = download_weather(
        client,
        config.raw_weather,
        latitude=settings.latitude,
        longitude=settings.longitude,
        model=settings.model,
        first=hours[0].date(),
        last=hours[-1].date(),
    )
    return clean_weather(read_weather(path), hours, hours[0], settings.max_missing_share)

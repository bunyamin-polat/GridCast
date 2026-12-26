"""Downloads and cleans demand and weather."""

from collections.abc import Mapping
from datetime import date, timedelta

import httpx
import pandas as pd

from gridcast.adapters import eia, nyiso
from gridcast.adapters.ewz import download_city_use, read_city_use
from gridcast.adapters.weather import COLUMNS, FEWER_COLUMNS, download_weather, read_weather
from gridcast.config import Config, Point
from gridcast.core.calendar import hours_in_days
from gridcast.core.demand import clean_demand, clean_recent_demand
from gridcast.core.weather import clean_weather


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

    if settings.source == "nyiso":
        demand_files, operator_files = (
            nyiso.download_months(client, folder, kind, first, last, allow_saved)
            for kind in (nyiso.DEMAND, nyiso.OPERATOR_FORECAST)
        )
        demand = nyiso.read_demand(demand_files, settings.zones)
        operator = nyiso.read_operator_forecast(operator_files, config.timezone)
    else:
        paths = eia.download_demand(client, folder, settings.region, first, last, allow_saved)
        demand = eia.read_demand(paths, settings.region)
        operator = eia.read_operator_forecast(paths, settings.region)
    limits = settings.plausible_mwh
    known = operator["operator_mwh"].between(limits.min, limits.max)
    wanted = operator["time"].isin(hours_in_days(first, last, config.timezone))
    return demand, operator[known & wanted]


def load_weather(client: httpx.Client, config: Config) -> pd.DataFrame:
    """Download and clean the weather forecasts for training."""
    settings = config.weather
    hours = hours_in_days(settings.period.start, settings.period.end, config.timezone)
    first_day = hours_in_days(settings.complete_from, settings.complete_from, config.timezone)
    return _load_all_points(client, config, hours, complete_from=first_day[0])


def _load_all_points(
    client: httpx.Client, config: Config, hours: pd.DatetimeIndex, complete_from: pd.Timestamp
) -> pd.DataFrame:
    """Download every point of a region and put them side by side in one table."""
    settings = config.weather

    def load(name: str, point: Point, columns: Mapping[str, str]) -> pd.DataFrame:
        path = download_weather(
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
        return read_weather(path, columns)

    weather = load("main", settings, COLUMNS)
    for name, point in settings.other_points.items():
        other = load(name, point, FEWER_COLUMNS).set_index("time").add_suffix(f"_{name}")
        weather = weather.merge(other, on="time", how="left", validate="one_to_one")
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
    return _load_all_points(client, config, hours, complete_from=hours[0])

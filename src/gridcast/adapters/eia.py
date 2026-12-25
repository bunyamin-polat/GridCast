"""Downloads and reads hourly demand from EIA-930."""

import logging
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pandas as pd

from gridcast.adapters.storage import save_version

logger = logging.getLogger(__name__)

URL = "https://www.eia.gov/electricity/gridmonitor/sixMonthFiles/EIA930_BALANCE_{half}.csv"
REGION = "Balancing Authority"
HOUR_END = "UTC Time at End of Hour"
DEMAND = "Demand (MW)"


def half_years(first: date, last: date) -> list[str]:
    """Name the six-month files that cover the given days, such as 2024_Jan_Jun."""
    return [
        f"{year}_{months}"
        for year in range(first.year, last.year + 1)
        for months, start, end in (
            ("Jan_Jun", date(year, 1, 1), date(year, 6, 30)),
            ("Jul_Dec", date(year, 7, 1), date(year, 12, 31)),
        )
        if start <= last and end >= first
    ]


def download_demand(client: httpx.Client, folder: Path, first: date, last: date) -> list[Path]:
    """Download every file that covers the given days and return the newest version of each."""
    paths = []
    for half in half_years(first, last):
        response = client.get(URL.format(half=half))
        response.raise_for_status()
        path = save_version(response.content, folder / half, ".csv", datetime.now(UTC))
        logger.info("demand %s: %s", half, path.name)
        paths.append(path)
    return paths


def read_demand(paths: list[Path], region: str) -> pd.DataFrame:
    """Read one region's demand as `time` (start of the hour, UTC) and `demand_mwh`."""
    parts = []
    for path in paths:
        table = pd.read_csv(
            path, usecols=[REGION, HOUR_END, DEMAND], thousands=",", encoding="utf-8-sig"
        )
        parts.append(table[table[REGION] == region])
    table = pd.concat(parts, ignore_index=True)

    # EIA names an hour by its end. This is the only place that shifts it to the start.
    hour_end = pd.to_datetime(table[HOUR_END], format="%m/%d/%Y %I:%M:%S %p", utc=True)
    hour_start = hour_end - pd.Timedelta(hours=1)
    # The average power over one hour in MW equals the energy used in that hour in MWh.
    return pd.DataFrame(
        {"time": hour_start.dt.as_unit("us"), "demand_mwh": table[DEMAND].astype(float)}
    )

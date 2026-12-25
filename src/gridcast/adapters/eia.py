"""Downloads and reads hourly demand from EIA-930."""

import gzip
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
OPERATOR_FORECAST = "Demand Forecast (MW)"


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


def download_demand(
    client: httpx.Client, folder: Path, first: date, last: date, allow_saved: bool = False
) -> list[Path]:
    """Download every file that covers the given days and return the newest version of each.

    With `allow_saved`, the newest saved version is used when a download fails.
    """
    paths = []
    for half in half_years(first, last):
        try:
            response = client.get(URL.format(half=half))
            response.raise_for_status()
        except httpx.HTTPError:
            saved = sorted((folder / half).glob("*.csv*"))
            if not allow_saved or not saved:
                raise
            logger.warning("EIA is not available, using the saved file %s", saved[-1].name)
            paths.append(saved[-1])
            continue
        # About 5 times smaller. mtime=0, so the same content always gives the same file.
        content = gzip.compress(response.content, mtime=0)
        path = save_version(content, folder / half, ".csv.gz", datetime.now(UTC))
        logger.info("demand %s: %s", half, path.name)
        paths.append(path)
    return paths


def read_demand(paths: list[Path], region: str) -> pd.DataFrame:
    """Read one region's demand as `time` (start of the hour, UTC) and `demand_mwh`."""
    return _read_column(paths, region, DEMAND, "demand_mwh")


def read_operator_forecast(paths: list[Path], region: str) -> pd.DataFrame:
    """Read the grid operator's own forecast as `time` and `operator_mwh`.

    Only for comparison. It is not published yet when we make our forecast.
    """
    return _read_column(paths, region, OPERATOR_FORECAST, "operator_mwh")


def _read_column(paths: list[Path], region: str, column: str, name: str) -> pd.DataFrame:
    parts = []
    for path in paths:
        table = pd.read_csv(
            path, usecols=[REGION, HOUR_END, column], thousands=",", encoding="utf-8-sig"
        )
        parts.append(table[table[REGION] == region])
    table = pd.concat(parts, ignore_index=True)

    # EIA names an hour by its end. This is the only place that shifts it to the start.
    hour_end = pd.to_datetime(table[HOUR_END], format="%m/%d/%Y %I:%M:%S %p", utc=True)
    hour_start = hour_end - pd.Timedelta(hours=1)
    # The average power over one hour in MW equals the energy used in that hour in MWh.
    return pd.DataFrame({"time": hour_start.dt.as_unit("us"), name: table[column].astype(float)})

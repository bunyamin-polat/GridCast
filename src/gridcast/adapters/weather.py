"""Downloads and reads past weather forecasts from Open-Meteo."""

import logging
import time
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pandas as pd

from gridcast.adapters.storage import save_version

logger = logging.getLogger(__name__)

URL = "https://previous-runs-api.open-meteo.com/v1/forecast"

# The values we use, with their unit. The source has several forecasts for each hour. We load the
# ones from one and from two days before it. `core/weather.py` decides which one we can use.
RADIATION = "radiation_wm2"
COLUMNS = {
    "temperature_2m (°C)": "temperature_c",
    "dew_point_2m (°C)": "dew_point_c",
    "wind_speed_10m (km/h)": "wind_speed_kmh",
    "cloud_cover (%)": "cloud_cover_pct",
    "shortwave_radiation (W/m²)": RADIATION,
}
# What we load for the other points of a region. More would add little and slow down training.
FEWER_COLUMNS = {
    key: name for key, name in COLUMNS.items() if name.endswith("_c") or name == RADIATION
}
# The source counts requests per minute. After too many, we wait for the next minute.
TRIES, WAIT_SECONDS = 5, 60
# The file starts with three lines about the location: names, values and an empty line.
LOCATION_LINES = 3


def download_weather(
    client: httpx.Client,
    folder: Path,
    latitude: float,
    longitude: float,
    model: str,
    first: date,
    last: date,
    columns: Mapping[str, str] = COLUMNS,
) -> Path:
    """Download the forecasts for the given UTC days and return the newest version."""
    names = [name for days in (1, 2) for name in _source_names(columns, days)]
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "models": model,
        "hourly": ",".join(name.split(" ")[0] for name in names),
        "start_date": first.isoformat(),
        "end_date": last.isoformat(),
        "timezone": "UTC",
        # The JSON answer holds a timer value, so its hash would change on every download.
        "format": "csv",
    }
    response = client.get(URL, params=params)
    for _ in range(TRIES - 1):
        if response.status_code != httpx.codes.TOO_MANY_REQUESTS:
            break
        logger.info("the weather source asks us to slow down, waiting for %d seconds", WAIT_SECONDS)
        time.sleep(WAIT_SECONDS)
        response = client.get(URL, params=params)
    response.raise_for_status()
    path = save_version(response.content, folder, ".csv", datetime.now(UTC))
    logger.info("weather %s: %s", folder.name, path.name)
    return path


def read_weather(
    path: Path, columns: Mapping[str, str] = COLUMNS, *, days_before: int
) -> pd.DataFrame:
    """Read the forecasts from one or two days before each hour, one row per hour.

    `time` is the start of the hour in UTC.
    """
    # The units are part of the column names, so a change of unit fails here.
    names = _source_names(columns, days_before)
    table = pd.read_csv(path, skiprows=LOCATION_LINES, usecols=["time", *names])
    table = table.rename(columns=names).astype(dict.fromkeys(columns.values(), float))
    start = pd.to_datetime(table["time"], format="%Y-%m-%dT%H:%M", utc=True)
    table["time"] = start.dt.as_unit("us")
    # Radiation is the average of the hour before its time stamp. The other values are for the
    # moment itself. Our hours are named by their start, so radiation comes from one hour later.
    radiation = table.set_index("time")[RADIATION]
    table[RADIATION] = radiation.reindex(table["time"] + pd.Timedelta(hours=1)).to_numpy()
    return table[["time", *columns.values()]]


def _source_names(columns: Mapping[str, str], days_before: int) -> dict[str, str]:
    """Return the full column names of the source, such as temperature_2m_previous_day2 (°C)."""
    return {
        key.replace(" ", f"_previous_day{days_before} ", 1): name for key, name in columns.items()
    }

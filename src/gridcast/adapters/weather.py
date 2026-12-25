"""Downloads and reads past weather forecasts from Open-Meteo."""

import logging
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pandas as pd

from gridcast.adapters.storage import save_version

logger = logging.getLogger(__name__)

URL = "https://previous-runs-api.open-meteo.com/v1/forecast"

# "previous_day2" is the value forecast 48 hours before the hour it describes. The forecast for
# tomorrow is made at 10:00 today, and "previous_day1" would not exist yet for tomorrow evening.
LEAD_TIME = "previous_day2"
RADIATION = "radiation_wm2"
COLUMNS = {
    f"temperature_2m_{LEAD_TIME} (°C)": "temperature_c",
    f"dew_point_2m_{LEAD_TIME} (°C)": "dew_point_c",
    f"wind_speed_10m_{LEAD_TIME} (km/h)": "wind_speed_kmh",
    f"cloud_cover_{LEAD_TIME} (%)": "cloud_cover_pct",
    f"shortwave_radiation_{LEAD_TIME} (W/m²)": RADIATION,
}
# What we load for the other points of a region. More would add little and slow down training.
FEWER_COLUMNS = {
    key: name for key, name in COLUMNS.items() if name.endswith("_c") or name == RADIATION
}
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
    response = client.get(
        URL,
        params={
            "latitude": latitude,
            "longitude": longitude,
            "models": model,
            "hourly": ",".join(name.split(" ")[0] for name in columns),
            "start_date": first.isoformat(),
            "end_date": last.isoformat(),
            "timezone": "UTC",
            # The JSON answer holds a timer value, so its hash would change on every download.
            "format": "csv",
        },
    )
    response.raise_for_status()
    path = save_version(response.content, folder, ".csv", datetime.now(UTC))
    logger.info("weather %s: %s", folder.name, path.name)
    return path


def read_weather(path: Path, columns: Mapping[str, str] = COLUMNS) -> pd.DataFrame:
    """Read the forecasts, one row per hour. `time` is the start of the hour in UTC."""
    # The units are part of the column names, so a change of unit fails here.
    table = pd.read_csv(path, skiprows=LOCATION_LINES, usecols=["time", *columns])
    table = table.rename(columns=columns).astype(dict.fromkeys(columns.values(), float))
    time = pd.to_datetime(table["time"], format="%Y-%m-%dT%H:%M", utc=True)
    table["time"] = time.dt.as_unit("us")
    # Radiation is the average of the hour before its time stamp. The other values are for the
    # moment itself. Our hours are named by their start, so radiation comes from one hour later.
    radiation = table.set_index("time")[RADIATION]
    table[RADIATION] = radiation.reindex(table["time"] + pd.Timedelta(hours=1)).to_numpy()
    return table[["time", *columns.values()]]

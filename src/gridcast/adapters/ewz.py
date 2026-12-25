"""Downloads and reads the electricity use of the city of Zurich, published by ewz.

Open data of the city of Zurich (CC0):
https://data.stadt-zuerich.ch/dataset/ewz_stromabgabe_netzebenen_stadt_zuerich
"""

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pandas as pd

from gridcast.adapters.download import fetch, newest_saved
from gridcast.adapters.storage import save_version

logger = logging.getLogger(__name__)

URL = (
    "https://data.stadt-zuerich.ch/dataset/ewz_stromabgabe_netzebenen_stadt_zuerich/download/"
    "ewz_stromabgabe_netzebenen_stadt_zuerich.csv"
)
QUARTER_END = "Timestamp"
# Large customers on the medium-voltage grid, and homes and small companies on the low-voltage
# grid. Together they are the use of the whole city, in kWh per 15 minutes.
USE = ["Value_NE5", "Value_NE7"]

# The file is sorted by time and usually about a week behind.
MAX_AGE = timedelta(days=45)


def download_city_use(client: httpx.Client, folder: Path, allow_saved: bool = False) -> Path:
    """Download the file, which holds all years, and return the newest version.

    With `allow_saved`, the newest saved version is used when the download fails.
    """
    try:
        content = fetch(client, URL, lambda content: _is_complete(content, datetime.now(UTC)))
    except httpx.HTTPError:
        saved = newest_saved(folder)
        if not allow_saved or saved is None:
            raise
        logger.warning("ewz is not available, using the saved file %s", saved.name)
        return saved
    path = save_version(content, folder, ".csv.gz", datetime.now(UTC))
    logger.info("city use: %s", path.name)
    return path


def _is_complete(content: bytes, now: datetime) -> bool:
    """Check that the last line is whole and recent. A file that stops early ends in the past."""
    last_line = content.rstrip(b"\r\n").rpartition(b"\n")[2].decode(errors="replace")
    try:
        last = datetime.fromisoformat(last_line.split(",")[0])
    except ValueError:
        return False
    return content.endswith(b"\n") and last.tzinfo is not None and now - last < MAX_AGE


def read_city_use(path: Path) -> pd.DataFrame:
    """Read the use per hour as `time` (start of the hour, UTC) and `demand_mwh`."""
    table = pd.read_csv(path, usecols=[QUARTER_END, *USE])
    # A quarter is named by its end, so 00:15 is the time from 00:00 to 00:15.
    end = pd.to_datetime(table[QUARTER_END], format="%Y-%m-%dT%H:%M:%SZ", utc=True)
    start = end - pd.Timedelta(minutes=15)
    quarters = table[USE].sum(axis="columns", min_count=len(USE))

    # An hour only counts when all four quarters are there.
    hours = quarters.groupby(start.dt.floor("h")).sum(min_count=4) / 1000
    return pd.DataFrame(
        {"time": pd.DatetimeIndex(hours.index).as_unit("us"), "demand_mwh": hours.to_numpy()}
    )

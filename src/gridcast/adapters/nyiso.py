"""Downloads and reads hourly demand from the New York grid operator, NYISO.

NYISO divides the state into 11 zones. Together they are the demand of the state, the same numbers
that EIA publishes a day later. The operator's own forecast comes from here too.
"""

import io
import logging
import zipfile
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pandas as pd

from gridcast.adapters.download import fetch, newest_saved
from gridcast.adapters.storage import save_version
from gridcast.core.calendar import hours_in_days

logger = logging.getLogger(__name__)

URL = "https://mis.nyiso.com/public/csv/{kind}/{month:%Y%m}01{kind}_csv.zip"
DEMAND = "palIntegrated"
OPERATOR_FORECAST = "isolf"

# New York is this many hours behind UTC, in winter and in summer.
HOURS_BEHIND = {"EST": 5, "EDT": 4}


def download_months(
    client: httpx.Client,
    folder: Path,
    kind: str,
    first: date,
    last: date,
    allow_saved: bool = False,
) -> list[Path]:
    """Download one file for every month of the given days and return the newest versions.

    The file of the current month grows every hour. With `allow_saved`, the newest saved version is
    used when a download fails, and a new month may still be without a file.
    """
    paths = []
    for period in pd.period_range(first, last, freq="M"):
        month = period.start_time
        versions = folder / kind / f"{month:%Y_%m}"
        try:
            content = fetch(client, URL.format(kind=kind, month=month), _is_complete)
        except httpx.HTTPError:
            saved = newest_saved(versions, ".zip")
            if allow_saved and saved is None and paths:
                # On the last day of a month, tomorrow is in a file that does not exist yet.
                logger.info("there is no %s file for %s yet", kind, f"{month:%B %Y}")
                continue
            if not allow_saved or saved is None:
                raise
            logger.warning("NYISO is not available, using the saved file %s", saved.name)
            paths.append(saved)
            continue
        paths.append(save_version(content, versions, ".zip", datetime.now(UTC)))
    logger.info("%s: %d months, the newest file is %s", kind, len(paths), paths[-1].name)
    return paths


def _is_complete(content: bytes) -> bool:
    """A zip file has its table of contents at the end, so a part of a file does not open."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as file:
            return file.testzip() is None
    except zipfile.BadZipFile:
        return False


def read_demand(paths: list[Path], zones: Mapping[str, str]) -> pd.DataFrame:
    """Read the demand of the state as `demand_mwh`, and of each zone as `demand_mwh_<zone>`.

    `zones` has our name for each zone and the name in the files. `time` is the start of the hour
    in UTC. The state only has a value when all zones have one.
    """
    table = pd.concat([day for _, day in _read_days(paths)], ignore_index=True)
    # The files use local time. When the clocks go back, only the time zone tells 01:00 from 01:00.
    behind = pd.to_timedelta(table["Time Zone"].map(HOURS_BEHIND), unit="h")
    local = pd.to_datetime(table["Time Stamp"], format="%m/%d/%Y %H:%M:%S")
    table["time"] = (local + behind).dt.tz_localize("UTC").dt.as_unit("us")

    by_zone = table.drop_duplicates(["time", "Name"], keep="last").pivot(
        index="time", columns="Name", values="Integrated Load"
    )
    # The average power over one hour in MW equals the energy used in that hour in MWh.
    demand = pd.DataFrame(
        {f"demand_mwh_{zone}": by_zone[name].astype(float) for zone, name in zones.items()}
    )
    demand.insert(0, "demand_mwh", demand.sum(axis="columns", min_count=len(zones)))
    return demand.rename_axis("time").reset_index()


def read_operator_forecast(paths: list[Path], timezone: ZoneInfo) -> pd.DataFrame:
    """Read the grid operator's forecast for the state as `time` and `operator_mwh`.

    There is one file per day, published between about 07:00 and 08:30 on the day before. It covers
    six days, and we only use the first one.
    """
    parts = []
    for day, table in _read_days(paths):
        local_day = pd.to_datetime(table["Time Stamp"], format="%m/%d/%Y %H:%M").dt.date == day
        values = table.loc[local_day, "NYISO"].astype(float).to_numpy()
        hours = hours_in_days(day, day, timezone)
        # The rows are in time order and have no time zone, so we count them.
        if len(values) != len(hours):
            logger.warning("the operator's forecast for %s has %d hours", day, len(values))
            continue
        parts.append(pd.DataFrame({"time": hours, "operator_mwh": values}))
    return pd.concat(parts, ignore_index=True)


def _read_days(paths: list[Path]) -> Iterator[tuple[date, pd.DataFrame]]:
    """Read the files of all days. A name starts with the day, such as 20261225isolf.csv."""
    for path in paths:
        with zipfile.ZipFile(path) as month:
            for name in sorted(month.namelist()):
                day = datetime.strptime(name[:8], "%Y%m%d").date()  # noqa: DTZ007
                yield day, pd.read_csv(io.BytesIO(month.read(name)))

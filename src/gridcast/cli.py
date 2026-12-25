"""Commands to run GridCast from the terminal."""

import argparse
import logging
from pathlib import Path

import httpx
import pandas as pd

from gridcast.adapters.eia import download_demand, read_demand
from gridcast.adapters.weather import download_weather, read_weather
from gridcast.config import Config, load_config
from gridcast.core.calendar import hours_in_days
from gridcast.core.demand import clean_demand
from gridcast.core.weather import clean_weather

logger = logging.getLogger(__name__)


def load_demand(client: httpx.Client, config: Config) -> pd.DataFrame:
    """Download and clean demand."""
    settings = config.demand
    first, last = settings.period.start, settings.period.end
    paths = download_demand(client, config.paths.raw / "eia", first, last)
    return clean_demand(
        read_demand(paths, settings.region),
        hours=hours_in_days(first, last, config.timezone),
        min_mwh=settings.plausible_mwh.min,
        max_mwh=settings.plausible_mwh.max,
        max_missing_share=settings.max_missing_share,
    )


def load_weather(client: httpx.Client, config: Config) -> pd.DataFrame:
    """Download and clean weather forecasts."""
    settings = config.weather
    hours = hours_in_days(settings.period.start, settings.period.end, config.timezone)
    path = download_weather(
        client,
        config.paths.raw / "weather",
        latitude=settings.latitude,
        longitude=settings.longitude,
        model=settings.model,
        # The last local day ends on the next UTC day.
        first=hours[0].date(),
        last=hours[-1].date(),
    )
    return clean_weather(read_weather(path), hours, settings.max_missing_share)


def save_table(table: pd.DataFrame, name: str, config: Config) -> None:
    """Save a checked table and report its missing values."""
    config.paths.interim.mkdir(parents=True, exist_ok=True)
    output = config.paths.interim / f"{name}.parquet"
    table.to_parquet(output, index=False)

    missing = table.loc[table.isna().any(axis="columns"), "time"].dt.tz_convert(config.timezone)
    logger.info("saved %d hours to %s, %d with missing values", len(table), output, len(missing))
    for time in missing:
        logger.warning("%s: missing value at %s", name, time)


def main() -> None:
    parser = argparse.ArgumentParser(prog="gridcast", description=__doc__)
    parser.add_argument("command", choices=["data"])
    parser.add_argument("--config", type=Path, default=Path("configs/base.yaml"))
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    config = load_config(args.config)

    # The sources can be slow, and a failed connection is worth a few more tries.
    transport = httpx.HTTPTransport(retries=3)
    with httpx.Client(transport=transport, timeout=60, follow_redirects=True) as client:
        save_table(load_demand(client, config), "demand", config)
        save_table(load_weather(client, config), "weather", config)


if __name__ == "__main__":
    main()

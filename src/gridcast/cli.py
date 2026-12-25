"""Commands to run GridCast from the terminal."""

import argparse
import logging
from pathlib import Path

import httpx

from gridcast.adapters.eia import download_demand, read_demand
from gridcast.config import Config, load_config
from gridcast.core.calendar import hours_in_days
from gridcast.core.demand import clean_demand

logger = logging.getLogger(__name__)


def load_demand_data(config: Config) -> None:
    """Download demand, clean it and save one checked table."""
    settings = config.demand
    first, last = settings.period.start, settings.period.end
    # EIA can be slow, and a failed connection is worth a few more tries.
    transport = httpx.HTTPTransport(retries=3)
    with httpx.Client(transport=transport, timeout=60, follow_redirects=True) as client:
        paths = download_demand(client, config.paths.raw / "eia", first, last)

    demand = clean_demand(
        read_demand(paths, settings.region),
        hours=hours_in_days(first, last, config.timezone),
        min_mwh=settings.plausible_mwh.min,
        max_mwh=settings.plausible_mwh.max,
        max_missing_share=settings.max_missing_share,
    )
    config.paths.interim.mkdir(parents=True, exist_ok=True)
    output = config.paths.interim / "demand.parquet"
    demand.to_parquet(output, index=False)

    missing = demand.loc[demand["demand_mwh"].isna(), "time"].dt.tz_convert(config.timezone)
    logger.info("saved %d hours to %s, %d missing", len(demand), output, len(missing))
    for time in missing:
        logger.warning("no usable demand at %s", time)


def main() -> None:
    parser = argparse.ArgumentParser(prog="gridcast", description=__doc__)
    parser.add_argument("command", choices=["data"])
    parser.add_argument("--config", type=Path, default=Path("configs/base.yaml"))
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    load_demand_data(load_config(args.config))


if __name__ == "__main__":
    main()

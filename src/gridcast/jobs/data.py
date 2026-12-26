"""Saves all source data for training."""

import logging
from pathlib import Path

import pandas as pd

from gridcast.adapters.forecast_store import open_store
from gridcast.adapters.storage import newest_versions
from gridcast.config import WEATHER_TABLES, Config
from gridcast.jobs.sources import load_demand, load_weather, open_client

logger = logging.getLogger(__name__)

RAW_FILES = "raw_files.txt"


def run_data(config: Config) -> None:
    """Download, check and save all source data."""
    with open_client() as client:
        demand, operator = load_demand(client, config)
        save_table(demand, "demand", config)
        if operator is not None:
            save_table(operator, "operator_forecast", config)
        # Both choices, because the model in use can be older than the settings.
        for choice, weather in load_weather(client, config).items():
            save_table(weather, WEATHER_TABLES[choice], config)
    (config.interim / RAW_FILES).write_text("\n".join(newest_raw_files(config)))


def list_raw_files(config: Config) -> Path:
    """Write down which raw files the current tables come from, to store it next to a model.

    These are the files behind the tables from `make data`, and the newest ones after that.
    """
    saved = config.interim / RAW_FILES
    before = saved.read_text().splitlines() if saved.exists() else ["unknown, run `make data`"]
    lines = ["Tables from `make data`:", *before, "", "Newest files:", *newest_raw_files(config)]
    config.reports.mkdir(parents=True, exist_ok=True)
    output = config.reports / RAW_FILES
    output.write_text("\n".join(lines) + "\n")
    return output


def newest_raw_files(config: Config) -> list[str]:
    """Return the newest raw files of demand and weather."""
    demand = config.paths.raw / config.demand.source
    return [*newest_versions(demand), *newest_versions(config.raw_weather)]


def run_tables(config: Config) -> None:
    """Create the tables in Postgres. After that, dbt can build the views on top of them."""
    with open_store(config.region.key, **config.database.model_dump()) as store:
        store.create_tables()
    logger.info("the tables are ready")


def save_table(table: pd.DataFrame, name: str, config: Config) -> None:
    """Save a checked table and report its missing values."""
    config.interim.mkdir(parents=True, exist_ok=True)
    output = config.interim / f"{name}.parquet"
    table.to_parquet(output, index=False)

    logger.info("saved %d hours to %s", len(table), output)
    for column, count in table.isna().sum().items():
        if count > 0:
            logger.warning("%s: %d hours without a value", column, count)

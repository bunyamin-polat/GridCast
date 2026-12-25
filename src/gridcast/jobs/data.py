"""Saves all source data for training."""

import logging

import pandas as pd

from gridcast.config import Config
from gridcast.jobs.sources import load_demand, load_weather, open_client

logger = logging.getLogger(__name__)


def run_data(config: Config) -> None:
    """Download, check and save all source data."""
    with open_client() as client:
        demand, operator = load_demand(client, config)
        save_table(demand, "demand", config)
        if operator is not None:
            save_table(operator, "operator_forecast", config)
        save_table(load_weather(client, config), "weather", config)


def save_table(table: pd.DataFrame, name: str, config: Config) -> None:
    """Save a checked table and report its missing values."""
    config.interim.mkdir(parents=True, exist_ok=True)
    output = config.interim / f"{name}.parquet"
    table.to_parquet(output, index=False)

    logger.info("saved %d hours to %s", len(table), output)
    for column, count in table.isna().sum().items():
        if count > 0:
            logger.warning("%s: %d hours without a value", column, count)

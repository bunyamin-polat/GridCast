"""Loads the tables that `make data` saved and turns them into model inputs."""

from datetime import date

import pandas as pd

from gridcast.config import Config
from gridcast.core.calendar import hours_in_days
from gridcast.core.features import TEMPERATURE, build_features


def load_dataset(
    config: Config, first: date, last: date, temperature_change: float = 0
) -> pd.DataFrame:
    """Build features and add actual demand for the given local days.

    `temperature_change` makes the whole weather forecast warmer or colder, to ask "what if".
    """
    demand, weather = load_tables(config)
    weather[[name for name in weather if name.startswith(TEMPERATURE)]] += temperature_change
    return make_dataset(config, demand, weather, first, last)


def load_tables(config: Config) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Read demand and weather as `make data` saved them."""
    folder = config.interim
    return pd.read_parquet(folder / "demand.parquet"), pd.read_parquet(folder / "weather.parquet")


def make_dataset(
    config: Config, demand: pd.DataFrame, weather: pd.DataFrame, first: date, last: date
) -> pd.DataFrame:
    """Build features and add actual demand for the given local days."""
    hours = hours_in_days(first, last, config.timezone)
    features = build_features(demand, weather, hours, config.timezone, config.features)
    return features.merge(demand, on="time", how="left", validate="one_to_one")

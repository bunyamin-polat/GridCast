"""Loads the tables that `make data` saved and turns them into model inputs."""

from datetime import date

import pandas as pd

from gridcast.config import Config
from gridcast.core.calendar import hours_in_days
from gridcast.core.features import build_features


def load_dataset(
    config: Config, first: date, last: date, temperature_change: float = 0
) -> pd.DataFrame:
    """Build features and add actual demand for the given local days.

    `temperature_change` makes the whole weather forecast warmer or colder, to ask "what if".
    """
    demand = pd.read_parquet(config.paths.interim / "demand.parquet")
    weather = pd.read_parquet(config.paths.interim / "weather.parquet")
    weather["temperature_c"] += temperature_change
    hours = hours_in_days(first, last, config.timezone)
    features = build_features(demand, weather, hours, config.timezone, config.features)
    return features.merge(demand, on="time", how="left", validate="one_to_one")

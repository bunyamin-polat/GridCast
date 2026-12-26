"""Tests a model the way it is used: train on the past, forecast what comes next, repeat."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import pandas as pd

from gridcast.core.calendar import hours_in_days
from gridcast.core.features import is_zone_input

TARGET = "demand_mwh"


class Model(Protocol):
    """Everything that can be trained and can forecast."""

    def fit(self, features: pd.DataFrame, target: pd.Series) -> Any:  # noqa: ANN401
        """Learn from the inputs and the demand of past hours."""

    def predict(self, features: pd.DataFrame) -> Any:  # noqa: ANN401
        """Return the demand for each hour of the inputs."""


@dataclass(frozen=True)
class Block:
    """One round: train on `train`, then forecast `forecast`."""

    train: pd.DatetimeIndex
    forecast: pd.DatetimeIndex


def make_blocks(
    train_start: date, block_starts: tuple[date, ...], end: date, gap_hours: int, timezone: ZoneInfo
) -> list[Block]:
    """Split the days into rounds. The training part grows with every round.

    The gap leaves out the last hours before a block. When the first forecast of a block is
    made, those hours have not happened yet.
    """
    block_ends = [start - timedelta(days=1) for start in block_starts[1:]] + [end]
    blocks = []
    for start, last in zip(block_starts, block_ends, strict=True):
        forecast = hours_in_days(start, last, timezone)
        past = hours_in_days(train_start, start - timedelta(days=1), timezone)
        known = past[past < forecast[0] - pd.Timedelta(hours=gap_hours)]
        blocks.append(Block(train=known, forecast=forecast))
    return blocks


def feature_columns(dataset: pd.DataFrame, with_zones: bool = False) -> list[str]:
    """Return the model inputs: everything but the time and the actual demand.

    The demand of a zone, such as demand_mwh_buffalo, is also something we want to forecast.
    """
    names = [name for name in dataset if name != "time" and not name.startswith(TARGET)]
    return [name for name in names if with_zones or not is_zone_input(name)]


def fit(model: Model, dataset: pd.DataFrame) -> Model:
    """Train a model on the hours that have actual demand and a temperature forecast."""
    known = dataset[dataset[[TARGET, "temperature_c"]].notna().all(axis="columns")]
    zones = getattr(model, "zones", None)
    if zones is None:
        model.fit(known[feature_columns(dataset)], known[TARGET])
    else:
        demand = known[[f"{TARGET}_{zone}" for zone in zones]]
        model.fit(known[feature_columns(dataset, with_zones=True)], demand)
    return model


def predict(model: Model, dataset: pd.DataFrame) -> pd.Series:
    """Forecast every hour in the dataset."""
    values = model.predict(select_inputs(model, dataset))
    return pd.Series(values, index=dataset.index, dtype=float)


def select_inputs(model: Model, features: pd.DataFrame) -> pd.DataFrame:
    """Return the features this model was trained with, in its own order.

    The model in use can be older than the code and know fewer features.
    """
    names = getattr(model, "feature_names_in_", None)
    return features[feature_columns(features) if names is None else list(names)]


def run_backtest(
    make_model: Callable[[], Model], dataset: pd.DataFrame, blocks: list[Block]
) -> pd.Series:
    """Forecast all blocks, each with a new model that only saw the time before it."""
    forecasts = []
    for block in blocks:
        model = fit(make_model(), dataset[dataset["time"].isin(block.train)])
        forecasts.append(predict(model, dataset[dataset["time"].isin(block.forecast)]))
    return pd.concat(forecasts)

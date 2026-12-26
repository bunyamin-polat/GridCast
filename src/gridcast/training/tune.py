"""Looks for better model settings by trying random combinations."""

from collections.abc import Mapping, Sequence

import pandas as pd
from sklearn.model_selection import ParameterSampler

from gridcast.config import Config
from gridcast.training.backtest import TARGET, Block, run_backtest
from gridcast.training.models import model_from_config


def sample_settings(
    space: Mapping[str, Sequence[float | int]], trials: int, seed: int
) -> list[dict[str, float | int]]:
    """Choose random combinations. The same seed gives the same ones."""
    return list(ParameterSampler(dict(space), n_iter=trials, random_state=seed))


def score_settings(
    config: Config,
    name: str,
    settings: Mapping[str, float | int],
    dataset: pd.DataFrame,
    blocks: list[Block],
) -> float:
    """Return the error on the validation period when a model uses these settings."""
    forecast = run_backtest(lambda: model_from_config(config, name, settings), dataset, blocks)
    return float((forecast - dataset.loc[forecast.index, TARGET]).abs().mean())

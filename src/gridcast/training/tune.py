"""Looks for better model settings by trying random combinations."""

import logging
from collections.abc import Mapping, Sequence

import pandas as pd
from sklearn.model_selection import ParameterSampler

from gridcast.config import Config
from gridcast.training.backtest import TARGET, Block, run_backtest
from gridcast.training.models import make_model, model_from_config

logger = logging.getLogger(__name__)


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


def tune(
    name: str,
    space: Mapping[str, Sequence[float | int]],
    trials: int,
    dataset: pd.DataFrame,
    blocks: list[Block],
    seed: int,
) -> pd.DataFrame:
    """Score random combinations with the backtest and return them, best first."""
    results = []
    for parameters in sample_settings(space, trials, seed):
        forecast = run_backtest(lambda p=parameters: make_model(name, p, seed), dataset, blocks)
        mae = (forecast - dataset.loc[forecast.index, TARGET]).abs().mean()
        results.append({**parameters, "mae": mae})
        logger.info("%s: MAE %.0f with %s", name, mae, parameters)
    return pd.DataFrame(results).sort_values("mae", ignore_index=True)

"""Looks for better model settings by trying random combinations."""

import logging
from collections.abc import Mapping, Sequence

import pandas as pd
from sklearn.model_selection import ParameterSampler

from gridcast.training.backtest import TARGET, Block, run_backtest
from gridcast.training.models import make_model

logger = logging.getLogger(__name__)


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
    for parameters in ParameterSampler(dict(space), n_iter=trials, random_state=seed):
        forecast = run_backtest(lambda p=parameters: make_model(name, p, seed), dataset, blocks)
        mae = (forecast - dataset.loc[forecast.index, TARGET]).abs().mean()
        results.append({**parameters, "mae": mae})
        logger.info("%s: MAE %.0f with %s", name, mae, parameters)
    return pd.DataFrame(results).sort_values("mae", ignore_index=True)

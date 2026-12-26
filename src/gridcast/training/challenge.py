"""Lets a new model compete with the model in use, on days neither has seen."""

from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from gridcast.config import Config
from gridcast.core.gate import Check, check_against_champion, check_against_naive
from gridcast.core.metrics import Difference, compare_errors
from gridcast.training.backtest import TARGET, Model, fit, make_blocks, predict, run_backtest
from gridcast.training.evaluate import score_forecasts
from gridcast.training.models import make_model, model_from_config


@dataclass(frozen=True)
class Challenge:
    """The result of a competition between the model in use and a new one."""

    scores: pd.DataFrame
    checks: list[Check]
    difference: Difference  # above zero, the new model is worse


def compare_with_champion(
    dataset: pd.DataFrame,
    champion: Model,
    last: date,
    config: Config,
    champion_dataset: pd.DataFrame | None = None,
) -> Challenge:
    """Compare both models week by week on the newest days, up to and including `last`.

    Before each week, the challenger is trained again on everything up to 48 hours before it. The
    champion stays as it is. This shows what we want to know: does training on newer data help?

    `champion_dataset` has the same hours, for a champion that was trained with other weather.
    """
    window = config.retraining.window_days
    first = last - timedelta(days=window - 1)
    # Nothing is scored in the first week. Without it, both models could have the same data.
    weeks = tuple(first + timedelta(days=days) for days in range(7, window, 7))
    blocks = make_blocks(
        config.split.train.start, weeks, last, config.backtest.gap_hours, config.timezone
    )

    challenger = run_backtest(lambda: model_from_config(config), dataset, blocks)
    return _judge(dataset, champion, challenger, config, champion_dataset)


def compare_setups(
    dataset: pd.DataFrame,
    champion: Model,
    trained_until: date,
    first: date,
    config: Config,
    champion_dataset: pd.DataFrame | None = None,
) -> tuple[Model, Challenge]:
    """Train the current settings on the same period as the champion, and compare both.

    Use this after changing the features or settings. Both models end at `trained_until`, so only
    the setup is different, not the age of the data. Days from `first` on are scored.
    """
    day = dataset["time"].dt.tz_convert(config.timezone).dt.date
    model = model_from_config(config)
    fit(model, dataset[day <= trained_until])
    challenger = predict(model, dataset[day >= first])
    return model, _judge(dataset, champion, challenger, config, champion_dataset)


def _judge(
    dataset: pd.DataFrame,
    champion: Model,
    challenger: pd.Series,
    config: Config,
    champion_dataset: pd.DataFrame | None,
) -> Challenge:
    """Score both models and the naive forecast on the same hours."""
    scored = dataset.loc[challenger.index]
    seen = scored if champion_dataset is None else champion_dataset.loc[challenger.index]
    if not seen["time"].equals(scored["time"]):
        raise ValueError("both models must forecast the same hours")
    forecasts = {
        "naive": predict(make_model("naive", {}, config.models.seed), scored),
        "champion": predict(champion, seen),
        "challenger": challenger,
    }
    scores = score_forecasts(
        dataset,
        forecasts,
        config.timezone,
        config.evaluation.peak_hours,
        config.evaluation.extreme_share,
    )
    checks = [
        *check_against_naive(scores, "challenger", config.gate.min_improvement),
        check_against_champion(scores, "challenger", "champion"),
    ]
    champion_error, challenger_error = (
        (forecasts[name] - scored[TARGET]).abs() for name in ("champion", "challenger")
    )
    day = scored["time"].dt.tz_convert(config.timezone).dt.date
    return Challenge(scores, checks, compare_errors(champion_error, challenger_error, day))

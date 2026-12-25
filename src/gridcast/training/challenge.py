"""Lets a new model compete with the model in use, on days neither has seen."""

from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from gridcast.config import Config
from gridcast.core.gate import Check, check_against_champion, check_against_naive
from gridcast.training.backtest import Model, fit, make_blocks, predict, run_backtest
from gridcast.training.evaluate import score_forecasts
from gridcast.training.models import make_model


@dataclass(frozen=True)
class Challenge:
    scores: pd.DataFrame
    checks: list[Check]


def compare_with_champion(
    dataset: pd.DataFrame, champion: Model, last: date, config: Config
) -> Challenge:
    """Compare both models week by week on the newest days, up to and including `last`.

    Before each week, the challenger is trained again on everything up to 48 hours before it. The
    champion stays as it is. This shows what we want to know: does training on newer data help?
    """
    window, name = config.retraining.window_days, config.models.final
    first = last - timedelta(days=window - 1)
    # Nothing is scored in the first week. Without it, both models could have the same data.
    weeks = tuple(first + timedelta(days=days) for days in range(7, window, 7))
    blocks = make_blocks(
        config.split.train.start, weeks, last, config.backtest.gap_hours, config.timezone
    )

    def new_model() -> Model:
        return make_model(name, config.models.parameters[name], config.models.seed)

    return _judge(dataset, champion, run_backtest(new_model, dataset, blocks), config)


def compare_setups(
    dataset: pd.DataFrame, champion: Model, trained_until: date, first: date, config: Config
) -> tuple[Model, Challenge]:
    """Train the current settings on the same period as the champion, and compare both.

    Use this after changing the features or settings. Both models end at `trained_until`, so only
    the setup is different, not the age of the data. Days from `first` on are scored.
    """
    name = config.models.final
    day = dataset["time"].dt.tz_convert(config.timezone).dt.date
    model = make_model(name, config.models.parameters[name], config.models.seed)
    fit(model, dataset[day <= trained_until])
    challenger = predict(model, dataset[day >= first])
    return model, _judge(dataset, champion, challenger, config)


def _judge(
    dataset: pd.DataFrame, champion: Model, challenger: pd.Series, config: Config
) -> Challenge:
    """Score both models and the naive forecast on the same hours."""
    scored = dataset.loc[challenger.index]
    forecasts = {
        "naive": predict(make_model("naive", {}, config.models.seed), scored),
        "champion": predict(champion, scored),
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
    return Challenge(scores, checks)

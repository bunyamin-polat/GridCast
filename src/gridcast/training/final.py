"""Trains the chosen model once more and checks it on the test period."""

from dataclasses import dataclass

import pandas as pd

from gridcast.config import Config
from gridcast.core.gate import Check, check_against_naive, check_behaviour
from gridcast.training.backtest import Model, fit, make_blocks, predict
from gridcast.training.dataset import load_dataset
from gridcast.training.evaluate import score_forecasts
from gridcast.training.models import make_model


@dataclass(frozen=True)
class FinalResult:
    model: Model
    test: pd.DataFrame  # features and actual demand of the test period
    forecasts: dict[str, pd.Series]
    scores: pd.DataFrame
    checks: list[Check]


def train_and_test(config: Config) -> FinalResult:
    """Train on everything before the test period, forecast the test period and run the gate."""
    split, name = config.split, config.models.final
    dataset = load_dataset(config, split.train.start, split.test.end)
    [block] = make_blocks(
        split.train.start,
        (split.test.start,),
        split.test.end,
        config.backtest.gap_hours,
        config.timezone,
    )
    train = dataset[dataset["time"].isin(block.train)]
    test = dataset[dataset["time"].isin(block.forecast)]

    models = {
        "naive": make_model("naive", {}, config.models.seed),
        name: make_model(name, config.models.parameters[name], config.models.seed),
    }
    forecasts = {key: predict(fit(model, train), test) for key, model in models.items()}
    scores = score_forecasts(
        test,
        forecasts,
        config.timezone,
        config.evaluation.peak_hours,
        config.evaluation.extreme_share,
    )
    checks = [
        *check_against_naive(scores, name, config.gate.min_improvement),
        *_check_weather_response(models[name], config),
    ]
    return FinalResult(models[name], test, forecasts, scores, checks)


def train_for_use(config: Config) -> tuple[Model, list[Check]]:
    """Train the tested setup again on all data, including the test period.

    The newest data is the most useful for the next forecasts. The behaviour checks run again,
    because this is a new model.
    """
    name = config.models.final
    dataset = load_dataset(config, config.split.train.start, config.split.test.end)
    model = make_model(name, config.models.parameters[name], config.models.seed)
    return fit(model, dataset), _check_weather_response(model, config)


def _check_weather_response(model: Model, config: Config) -> list[Check]:
    """Ask "what if" on the validation period: hot hours get hotter, cold hours get colder."""
    period, change = config.split.validation, config.gate.temperature_change_c
    normal = load_dataset(config, period.start, period.end)
    hot = normal["temperature_c"] > config.features.cooling_above_c
    cold = normal["temperature_c"] < config.features.heating_below_c
    before = predict(model, normal)

    checks = []
    for name, mask, degrees in (
        (f"hot hours, {change:g} °C hotter", hot, change),
        (f"cold hours, {change:g} °C colder", cold, -change),
    ):
        changed = load_dataset(config, period.start, period.end, temperature_change=degrees)
        checks.append(check_behaviour(name, before[mask], predict(model, changed)[mask]))
    return checks


def compare_with_operator(result: FinalResult, operator: pd.DataFrame, name: str) -> pd.Series:
    """Compare our MAE with the grid operator's own forecast, on hours where both exist."""
    data = result.test.assign(ours=result.forecasts[name]).merge(operator, on="time")
    data = data.dropna(subset=["demand_mwh", "operator_mwh"])
    return pd.Series(
        {
            "ours": (data["ours"] - data["demand_mwh"]).abs().mean(),
            "operator": (data["operator_mwh"] - data["demand_mwh"]).abs().mean(),
            "hours": len(data),
        }
    )

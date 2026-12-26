from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from gridcast.adapters.registry import RegisteredModel
from gridcast.config import Config, load_config
from gridcast.core.calendar import hours_in_days
from gridcast.jobs.forecasting import expected_errors, first_fair_day
from gridcast.jobs.retraining import last_complete_day
from gridcast.training.backtest import feature_columns, fit
from gridcast.training.challenge import compare_setups, compare_with_champion
from gridcast.training.models import make_model

BASE = load_config("new_york", Path(__file__).parents[2] / "configs")
LAST = date(2026, 6, 28)
CHANGE = pd.Timestamp("2026-06-01", tz=BASE.timezone)


@pytest.fixture
def config() -> Config:
    train = BASE.split.train.model_copy(update={"start": date(2026, 3, 1)})
    parameters = {"xgboost": {"n_estimators": 60, "max_depth": 3}}
    return BASE.model_copy(
        update={
            "split": BASE.split.model_copy(update={"train": train}),
            "models": BASE.models.model_copy(update={"final": "xgboost", "parameters": parameters}),
        }
    )


def make_dataset(higher_since_june: float) -> pd.DataFrame:
    """Demand follows the temperature. From June on, it can be higher than before."""
    time = hours_in_days(date(2026, 3, 1), LAST, BASE.timezone)
    random = np.random.default_rng(0)
    temperature = random.uniform(-5, 35, len(time))
    change = higher_since_june * (time >= CHANGE)
    demand = pd.Series(15_000 + 300 * np.abs(temperature - 15) + change)
    return pd.DataFrame(
        {
            "time": time,
            "hour": time.tz_convert(BASE.timezone).hour,
            "day_of_week": time.tz_convert(BASE.timezone).day_of_week,
            "is_holiday": 0,
            "temperature_c": temperature,
            "demand_lag_168h": demand.shift(168).bfill(),
            "demand_lag_336h": demand.shift(336).bfill(),
            "demand_mwh": demand,
        }
    )


def train_champion(dataset: pd.DataFrame, config: Config) -> object:
    model = make_model("xgboost", config.models.parameters["xgboost"], seed=1)
    return fit(model, dataset[dataset["time"] < CHANGE])


def test_new_model_wins_after_demand_has_changed(config: Config) -> None:
    dataset = make_dataset(higher_since_june=4_000)

    result = compare_with_champion(dataset, train_champion(dataset, config), LAST, config)

    mae = result.scores[result.scores["slice"] == "all"].set_index("model")["mae"]
    assert mae["challenger"] < mae["champion"]
    assert result.checks[-1].passed


def test_only_the_weeks_after_the_first_are_scored(config: Config) -> None:
    dataset = make_dataset(higher_since_june=0)

    result = compare_with_champion(dataset, train_champion(dataset, config), LAST, config)

    assert result.scores.loc[result.scores["slice"] == "all", "days"].tolist() == [21, 21, 21]


def test_a_worse_new_model_does_not_pass(config: Config) -> None:
    dataset = make_dataset(higher_since_june=0)

    class Perfect:
        def predict(self, features: pd.DataFrame) -> pd.Series:
            assert list(features) == feature_columns(dataset)
            return 15_000 + 300 * (features["temperature_c"] - 15).abs()

    assert not compare_with_champion(dataset, Perfect(), LAST, config).checks[-1].passed


def test_a_day_counts_only_when_its_last_hour_is_there() -> None:
    time = hours_in_days(date(2026, 6, 1), date(2026, 6, 2), BASE.timezone)
    demand = pd.DataFrame({"time": time, "demand_mwh": 1.0})

    assert last_complete_day(demand, BASE) == date(2026, 6, 2)
    assert last_complete_day(demand.iloc[:-1], BASE) == date(2026, 6, 1)


def test_expected_error_uses_the_same_month_or_the_months_around_it() -> None:
    time = pd.DatetimeIndex(["2026-08-01", "2026-12-01", "2026-05-01"])
    reference = {
        "test_mae_all": 700,
        "test_mae_month_08": 1_100,
        "test_mae_month_11": 400,
        "test_mae_month_01": 600,
    }

    # December was not in the test: halfway between November and January. May has no neighbours.
    assert expected_errors(time, reference) == [1_100, 500, 700]


def test_errors_of_the_validation_period_come_before_those_of_an_old_test() -> None:
    reference = {"test_mae_all": 700, "validation_mae_all": 500, "validation_mae_month_08": 800}

    assert expected_errors(pd.DatetimeIndex(["2026-08-01", "2026-05-01"]), reference) == [800, 500]


def test_new_setup_competes_with_an_older_model_that_knows_fewer_features(config: Config) -> None:
    dataset = make_dataset(higher_since_june=0)
    old = dataset.drop(columns="temperature_c").assign(temperature_c=0.0)  # knew no temperature
    champion = train_champion(old.drop(columns="is_holiday"), config)
    first, trained_until = date(2026, 6, 2), date(2026, 5, 31)

    model, result = compare_setups(dataset, champion, trained_until, first, config)

    assert "is_holiday" in model.feature_names_in_
    assert "is_holiday" not in champion.feature_names_in_
    assert result.checks[-1].passed
    assert result.scores.loc[result.scores["slice"] == "all", "days"].tolist() == [27] * 3


def test_first_fair_day_comes_after_everything_the_model_has_seen() -> None:
    champion = RegisteredModel("1", {"trained_until": "2026-11-30"}, model=None)

    # The forecast for 1 December is made on 30 November, which was used for training.
    assert first_fair_day(champion, safe_lag_hours=48) == date(2026, 12, 2)

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from gridcast.config import load_config
from gridcast.core.calendar import hours_in_days
from gridcast.training.backtest import make_blocks
from gridcast.training.models import make_model, model_from_config
from gridcast.training.tune import sample_settings, score_settings

PARAMETERS = {
    "ridge": {"alpha": 0.001},
    "random_forest": {"n_estimators": 50, "min_samples_leaf": 1, "bootstrap": False},
    "xgboost": {"n_estimators": 300, "max_depth": 6, "learning_rate": 0.3},
    "two_step": {
        "n_estimators": 300,
        "max_depth": 6,
        "learning_rate": 0.3,
        "heating_below_c": 12,
        "cooling_above_c": 17,
    },
}
EVERY_MODEL = pytest.mark.parametrize("name", PARAMETERS)


def make_data(rows: int = 200) -> tuple[pd.DataFrame, pd.Series]:
    random = np.random.default_rng(0)
    features = pd.DataFrame(
        {
            "hour": np.arange(rows) % 24,
            "day_of_week": np.arange(rows) // 24 % 7,
            "month": 1,
            "is_holiday": 0,
            "temperature_c": random.uniform(-10, 35, rows),
            "demand_lag_168h": random.uniform(12_000, 25_000, rows),
            "demand_mean_168h": 18_000.0,
        }
    )
    features["temperature_mean_24h"] = features["temperature_c"]
    target = features["demand_lag_168h"] + 100 * features["temperature_c"]
    return features, target


@EVERY_MODEL
def test_model_can_memorise_a_tiny_dataset(name: str) -> None:
    features, target = make_data(30)

    predicted = make_model(name, PARAMETERS[name], seed=1).fit(features, target).predict(features)

    assert np.abs(predicted - target).mean() < 0.01 * target.mean()


@EVERY_MODEL
def test_same_seed_gives_the_same_forecast(name: str) -> None:
    features, target = make_data()

    first, second = (
        make_model(name, PARAMETERS[name], seed=1).fit(features, target).predict(features)
        for _ in range(2)
    )

    np.testing.assert_array_equal(first, second)


@EVERY_MODEL
def test_missing_inputs_and_new_labels_still_give_a_forecast(name: str) -> None:
    features, target = make_data()
    model = make_model(name, PARAMETERS[name], seed=1).fit(features, target)

    new = features.head(1).assign(month=7, demand_lag_168h=np.nan)

    assert np.isfinite(model.predict(new)).all()


def test_two_step_model_keeps_rising_above_the_hottest_day_it_has_seen() -> None:
    features, _ = make_data(2_000)
    target = 15_000 + 400 * (features["temperature_c"] - 17).clip(lower=0)
    hottest = features["temperature_c"].max()  # just below 35 °C
    noon = features[features["hour"] == 12].head(1)

    def rise_in_a_heat_wave(name: str) -> float:
        model = make_model(name, PARAMETERS[name], seed=1).fit(features, target)
        seen, record = (
            noon.assign(temperature_c=degrees, temperature_mean_24h=degrees)
            for degrees in (hottest, hottest + 5)
        )
        return float(model.predict(record)[0] - model.predict(seen)[0])

    # Five degrees more are worth 2,000 MWh. XGBoost alone does not notice them.
    assert rise_in_a_heat_wave("xgboost") == 0
    assert rise_in_a_heat_wave("two_step") == pytest.approx(2_000, rel=0.05)


def test_two_step_model_does_not_need_the_usual_level_for_a_single_day() -> None:
    features, target = make_data()
    model = make_model("two_step", PARAMETERS["two_step"], seed=1).fit(features, target)
    day = features.head(24)

    known = model.predict(day)
    unknown = model.predict(day.assign(demand_mean_168h=np.nan))

    assert np.abs(unknown - known).max() < 1_000


def test_limits_of_the_two_step_model_come_from_the_feature_settings() -> None:
    config = load_config("zurich", Path(__file__).parents[2] / "configs")

    model = model_from_config(config, "two_step")

    assert (model.heating_below_c, model.cooling_above_c) == (15, 20)
    assert model.trees.get_params()["n_estimators"] == 800


def test_unknown_model_is_an_error() -> None:
    with pytest.raises(ValueError, match="unknown model: magic"):
        make_model("magic", {}, seed=1)


def test_a_search_changes_only_the_settings_it_tries() -> None:
    config = load_config("new_york", Path(__file__).parents[2] / "configs")
    [settings] = sample_settings(config.search["zones"].space, 1, seed=1)

    model = model_from_config(config, "zones", settings)

    used = model.trees.get_params()
    assert {name: used[name] for name in settings} == settings
    assert len(model.zones) == 11
    assert sample_settings(config.search["zones"].space, 1, seed=1) == [settings]


def test_the_error_of_settings_comes_from_the_validation_period() -> None:
    config = load_config("new_york", Path(__file__).parents[2] / "configs")
    hours = hours_in_days(date(2025, 1, 1), date(2025, 1, 20), config.timezone)
    features, target = make_data(len(hours))
    dataset = features.assign(time=hours, demand_mwh=target)
    blocks = make_blocks(
        date(2025, 1, 1), (date(2025, 1, 11),), date(2025, 1, 20), 48, config.timezone
    )

    good, useless = (
        score_settings(config, "ridge", {"alpha": alpha}, dataset, blocks) for alpha in (0.001, 1e9)
    )

    assert good < useless

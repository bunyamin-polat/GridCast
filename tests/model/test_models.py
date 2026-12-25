from datetime import date
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from gridcast.core.calendar import hours_in_days
from gridcast.training.backtest import make_blocks
from gridcast.training.models import make_model
from gridcast.training.tune import tune

PARAMETERS = {
    "ridge": {"alpha": 0.001},
    "random_forest": {"n_estimators": 50, "min_samples_leaf": 1, "bootstrap": False},
    "xgboost": {"n_estimators": 300, "max_depth": 6, "learning_rate": 0.3},
}
EVERY_MODEL = pytest.mark.parametrize("name", PARAMETERS)


def make_data(rows: int = 200) -> tuple[pd.DataFrame, pd.Series]:
    random = np.random.default_rng(0)
    features = pd.DataFrame(
        {
            "hour": np.arange(rows) % 24,
            "day_of_week": np.arange(rows) // 24 % 7,
            "month": 1,
            "temperature_c": random.uniform(-10, 35, rows),
            "demand_lag_168h": random.uniform(12_000, 25_000, rows),
        }
    )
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


def test_unknown_model_is_an_error() -> None:
    with pytest.raises(ValueError, match="unknown model: magic"):
        make_model("magic", {}, seed=1)


def test_tuning_returns_the_best_settings_first() -> None:
    timezone = ZoneInfo("America/New_York")
    hours = hours_in_days(date(2025, 1, 1), date(2025, 1, 20), timezone)
    features, target = make_data(len(hours))
    dataset = features.assign(time=hours, demand_mwh=target)
    blocks = make_blocks(date(2025, 1, 1), (date(2025, 1, 11),), date(2025, 1, 20), 48, timezone)

    results = tune("ridge", {"alpha": [0.001, 1e9]}, 2, dataset, blocks, seed=1)

    assert results["alpha"].tolist() == [0.001, 1e9]
    assert results["mae"].is_monotonic_increasing

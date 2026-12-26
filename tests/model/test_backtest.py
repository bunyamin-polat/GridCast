from datetime import date
from typing import Self
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from gridcast.core.calendar import hours_in_days
from gridcast.training.backtest import feature_columns, make_blocks, run_backtest
from gridcast.training.baseline import SeasonalNaive
from gridcast.training.evaluate import score_forecasts

NEW_YORK = ZoneInfo("America/New_York")
BLOCKS = make_blocks(
    date(2025, 1, 1), (date(2025, 1, 11), date(2025, 1, 16)), date(2025, 1, 20), 48, NEW_YORK
)


def make_dataset() -> pd.DataFrame:
    time = hours_in_days(date(2025, 1, 1), date(2025, 1, 20), NEW_YORK)
    demand = np.arange(len(time), dtype=float) + 1000
    return pd.DataFrame(
        {
            "time": time,
            "temperature_c": 1.0,
            "demand_lag_168h": demand - 168,
            "demand_mwh": demand,
        }
    )


class Recorder:
    """A model that remembers what it was trained on and always answers with that number."""

    def fit(self, features: pd.DataFrame, target: pd.Series) -> Self:
        assert "demand_mwh" not in features
        self.last_seen = target.max()
        return self

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        return np.full(len(features), self.last_seen)


def test_blocks_cover_every_hour_once_and_training_grows() -> None:
    forecast = BLOCKS[0].forecast.append(BLOCKS[1].forecast)

    assert forecast.equals(hours_in_days(date(2025, 1, 11), date(2025, 1, 20), NEW_YORK))
    assert len(BLOCKS[0].train) < len(BLOCKS[1].train)


@pytest.mark.parametrize("block", BLOCKS)
def test_training_ends_48_hours_before_the_block(block: object) -> None:
    gap = block.forecast[0] - block.train[-1]

    # The last training hour itself takes one hour.
    assert gap == pd.Timedelta(hours=49)


def test_each_block_uses_a_model_trained_only_on_the_time_before_it() -> None:
    dataset = make_dataset()

    forecast = run_backtest(Recorder, dataset, BLOCKS)

    actual = dataset.loc[forecast.index, "demand_mwh"]
    assert forecast.nunique() == 2
    assert (forecast <= actual - 49).all()


@pytest.mark.parametrize("column", ["demand_mwh", "temperature_c"])
def test_hours_without_demand_or_temperature_are_not_used_for_training(column: str) -> None:
    dataset = make_dataset()
    last = dataset["time"] == BLOCKS[0].train[-1]
    expected = dataset.loc[last, "demand_mwh"].item() - 1
    dataset.loc[last, column] = np.nan

    forecast = run_backtest(Recorder, dataset, BLOCKS)

    assert forecast.iloc[0] == expected


def test_naive_uses_last_week_and_then_the_week_before() -> None:
    features = pd.DataFrame({"demand_lag_168h": [10.0, np.nan], "demand_lag_336h": [1.0, 2.0]})

    assert SeasonalNaive().fit(features, pd.Series()).predict(features).tolist() == [10.0, 2.0]


def test_models_with_different_hours_cannot_be_compared() -> None:
    dataset = make_dataset().assign(hour=0, day_of_week=0, is_holiday=0)
    forecast = dataset["demand_mwh"]

    with pytest.raises(ValueError, match="b does not forecast the same hours"):
        score_forecasts(dataset, {"a": forecast, "b": forecast.iloc[1:]}, NEW_YORK, (0,), 0.05)


def test_slices_without_hours_are_left_out() -> None:
    dataset = make_dataset().assign(hour=0, day_of_week=0, is_holiday=0)

    scores = score_forecasts(dataset, {"a": dataset["demand_mwh"]}, NEW_YORK, (0,), 0.05)

    assert "holiday" not in scores["slice"].tolist()
    assert scores["mae"].eq(0).all()


def test_naive_uses_the_newest_whole_week_it_has() -> None:
    features = pd.DataFrame({"demand_lag_48h": [1.0], "demand_lag_336h": [2.0]})

    assert SeasonalNaive().predict(features).tolist() == [2.0]
    with pytest.raises(ValueError, match="whole weeks"):
        SeasonalNaive().predict(features[["demand_lag_48h"]])


def test_actual_demand_is_never_a_model_input() -> None:
    names = ["time", "hour", "demand_lag_48h", "demand_mwh", "demand_mwh_buffalo"]
    dataset = pd.DataFrame(columns=names)

    assert feature_columns(dataset) == ["hour", "demand_lag_48h"]

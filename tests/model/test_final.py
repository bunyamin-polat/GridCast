from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from gridcast.config import Config, Period, Split, load_config
from gridcast.core.calendar import hours_in_days
from gridcast.training.final import compare_with_operator, train_and_test

CONFIGS = Path(__file__).parents[2] / "configs"


@pytest.fixture
def config(tmp_path: Path) -> Config:
    """Five months of made-up data in which demand has a U shape over temperature."""
    base = load_config("new_york", CONFIGS)
    hours = hours_in_days(date(2025, 1, 1), date(2025, 5, 31), base.timezone)
    random = np.random.default_rng(0)
    # The temperature jumps from day to day, so last week says little about today.
    temperature = np.repeat(random.uniform(-10, 35, len(hours) // 24 + 1), 24)[: len(hours)]
    demand = 15_000 + 300 * np.abs(temperature - 15)
    folder = tmp_path / base.region.key
    folder.mkdir()
    pd.DataFrame({"time": hours, "demand_mwh": demand}).to_parquet(folder / "demand.parquet")
    pd.DataFrame(
        {
            "time": hours,
            "temperature_c": temperature,
            "dew_point_c": 5.0,
            "wind_speed_kmh": 5.0,
            "cloud_cover_pct": 50.0,
            "radiation_wm2": 100.0,
        }
    ).to_parquet(folder / "weather_newest.parquet")

    split = Split(
        train=Period(start=date(2025, 1, 16), end=date(2025, 3, 31)),
        validation=Period(start=date(2025, 4, 1), end=date(2025, 4, 30)),
        test=Period(start=date(2025, 5, 1), end=date(2025, 5, 31)),
    )
    parameters = {"two_step": {"n_estimators": 60, "max_depth": 3}}
    return base.model_copy(
        update={
            "split": split,
            "models": base.models.model_copy(
                update={"final": "two_step", "parameters": parameters}
            ),
            "paths": base.paths.model_copy(update={"interim": tmp_path}),
        }
    )


def test_a_model_that_learned_the_weather_passes_the_gate(config: Config) -> None:
    result = train_and_test(config)

    assert [check.name for check in result.checks if not check.passed] == []
    local_days = result.test["time"].dt.tz_convert(config.timezone).dt.date
    assert (local_days.min(), local_days.max()) == (date(2025, 5, 1), date(2025, 5, 31))


def test_a_model_that_is_not_better_than_naive_does_not_pass(config: Config) -> None:
    path = config.interim / "demand.parquet"
    demand = pd.read_parquet(path)
    # Every week is exactly the same, so "same hour last week" is almost always right.
    week = np.random.default_rng(0).uniform(12_000, 25_000, 168)
    demand["demand_mwh"] = np.resize(week, len(demand))
    demand.loc[::50, "demand_mwh"] += 1  # a small error, so there is something to compare
    demand.to_parquet(path)

    result = train_and_test(config)

    assert not result.checks[0].passed


def test_operator_is_compared_only_where_both_have_a_value(config: Config) -> None:
    result = train_and_test(config)
    operator = result.test[["time"]].head(10).assign(operator_mwh=0.0)

    comparison = compare_with_operator(result, operator, "two_step")

    assert comparison["hours"] == 10
    assert comparison["ours"] < comparison["operator"]

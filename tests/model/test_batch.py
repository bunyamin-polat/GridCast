from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from gridcast.config import load_config
from gridcast.core.calendar import hours_in_days
from gridcast.core.quality import DataQualityError
from gridcast.inference.batch import DayForecast, forecast_day
from gridcast.inference.fallback import naive_forecast

CONFIG = load_config("new_york", Path(__file__).parents[2] / "configs")
DAY = date(2026, 11, 1)  # the clocks go back: 25 hours
HOURS = hours_in_days(DAY, DAY, CONFIG.timezone)


class LastWeekPlusOne:
    """A stand-in for the real model."""

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        assert not features["demand_lag_48h"].isna().any()
        return features["demand_lag_168h"].to_numpy() + 1


def make_demand() -> pd.DataFrame:
    time = hours_in_days(date(2026, 10, 9), DAY, CONFIG.timezone)
    return pd.DataFrame({"time": time, "demand_mwh": 10_000.0 + np.arange(len(time))})


def make_weather() -> pd.DataFrame:
    time = hours_in_days(date(2026, 10, 31), DAY, CONFIG.timezone)
    return pd.DataFrame(
        {
            "time": time,
            "temperature_c": 10.0,
            "dew_point_c": 5.0,
            "wind_speed_kmh": 5.0,
            "cloud_cover_pct": 50.0,
            "radiation_wm2": 100.0,
        }
    )


def run(
    demand: pd.DataFrame | None = None,
    load_weather: Callable[[], pd.DataFrame] = make_weather,
    load_model: Callable[[], Any] = lambda: ("7", LastWeekPlusOne()),
) -> DayForecast:
    demand = make_demand() if demand is None else demand
    return forecast_day(DAY, demand, load_weather, load_model, CONFIG)


def fail(*_: object) -> None:
    raise ConnectionError("service is down")


class Broken:
    def predict(self, features: pd.DataFrame) -> np.ndarray:
        return np.full(len(features), -5.0)


def test_model_forecast_covers_every_hour_of_the_day() -> None:
    forecast = run()

    assert (forecast.source, forecast.model_version) == ("model", "7")
    assert forecast.values.index.equals(HOURS)
    assert forecast.issue_time == pd.Timestamp("2026-10-31 10:00", tz=CONFIG.timezone)


@pytest.mark.parametrize(
    "broken",
    [
        {"load_weather": fail},
        {"load_model": fail},
        {"load_model": lambda: ("7", Broken())},
        {"load_weather": lambda: make_weather().assign(temperature_c=np.nan)},
    ],
    ids=["no weather", "no model", "impossible forecast", "empty weather"],
)
def test_any_problem_ends_in_last_weeks_demand(broken: dict[str, Any]) -> None:
    forecast = run(**broken)

    assert (forecast.source, forecast.model_version) == ("fallback", "naive")
    assert forecast.problem is not None
    pd.testing.assert_series_equal(forecast.values, naive_forecast(make_demand(), HOURS, 48))


def test_a_late_day_of_demand_still_gives_a_model_forecast() -> None:
    demand = make_demand()
    yesterday = demand["time"] >= pd.Timestamp("2026-10-30", tz=CONFIG.timezone)

    assert run(demand.assign(demand_mwh=demand["demand_mwh"].mask(yesterday))).source == "model"


def test_demand_after_the_forecast_time_changes_nothing() -> None:
    demand = make_demand()
    later = demand["time"] >= pd.Timestamp("2026-10-31 09:00", tz=CONFIG.timezone)

    changed = run(demand.assign(demand_mwh=demand["demand_mwh"].mask(later, 44_000)))

    pd.testing.assert_series_equal(changed.values, run().values)


def test_naive_forecast_goes_back_further_when_last_week_is_missing() -> None:
    demand = make_demand().set_index("time")["demand_mwh"]
    demand[HOURS[0] - pd.Timedelta(weeks=1)] = np.nan

    forecast = naive_forecast(demand.reset_index(), HOURS, 48)

    assert forecast.iloc[0] == demand[HOURS[0] - pd.Timedelta(weeks=2)]
    with pytest.raises(DataQualityError, match="no demand in earlier weeks"):
        naive_forecast(make_demand().tail(48), HOURS, 48)

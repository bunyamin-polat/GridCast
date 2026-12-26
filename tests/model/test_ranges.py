import numpy as np
import pandas as pd
import pytest

from gridcast.training.ranges import coverage, fit_range, predict_range


def make_year(seed: int) -> tuple[pd.DataFrame, pd.Series]:
    """The errors are small at night and ten times as large in the afternoon."""
    random = np.random.default_rng(seed)
    size = 24 * 365
    hour = np.arange(size) % 24
    usual_error = np.where((hour >= 12) & (hour < 18), 1_000, 100)
    forecast = pd.Series(15_000.0 + 100 * hour)
    table = pd.DataFrame(
        {
            "demand_mwh": forecast + random.normal(0, usual_error),
            "temperature_c": 10.0,
            "temperature_mean_24h": 10.0,
            "heating_degrees": 0.0,
            "cooling_degrees": 0.0,
            "hour": hour,
            "month": 1,
            "day_of_week": 1,
            "is_holiday": 0,
        }
    )
    return table, forecast


def test_the_range_is_wide_where_the_errors_are_large() -> None:
    model = fit_range(*make_year(seed=1), seed=42)
    new, forecast = make_year(seed=2)

    limits = predict_range(model, new, forecast)

    assert coverage(new["demand_mwh"], limits) == pytest.approx(0.8, abs=0.03)
    width = (limits["high_mwh"] - limits["low_mwh"]).groupby(new["hour"]).mean()
    assert width[14] > 5 * width[3]
    assert (limits["low_mwh"] <= forecast).all()
    assert (forecast <= limits["high_mwh"]).all()


def test_hours_without_demand_teach_nothing_and_do_not_count() -> None:
    table, forecast = make_year(seed=1)
    table.loc[:100, "demand_mwh"] = np.nan

    limits = predict_range(fit_range(table, forecast, seed=42), table, forecast)

    assert limits.notna().all(axis=None)
    assert 0.7 < coverage(table["demand_mwh"], limits) < 0.9

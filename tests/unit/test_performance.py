from datetime import date
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from gridcast.adapters.registry import RegisteredModel
from gridcast.jobs.forecasting import first_fair_day
from gridcast.monitoring.performance import compare_forecasts

NEW_YORK = ZoneInfo("America/New_York")
# Sunday 23:00 and Monday 00:00 in New York.
HOURS = pd.DatetimeIndex(["2026-12-07 04:00", "2026-12-07 05:00"], tz="UTC")


def test_errors_per_week_and_in_total() -> None:
    actual = pd.Series([100.0, 100.0], index=HOURS)

    result = compare_forecasts(
        actual, {"a": actual + 10, "b": actual - [20, 40]}, NEW_YORK
    ).set_index("week")

    assert result.index.tolist() == ["2026-11-30", "2026-12-07", "all"]
    assert result["a"].tolist() == [10, 10, 10]
    assert result["b"].tolist() == [20, 40, 30]


def test_only_hours_that_every_forecast_has_are_compared() -> None:
    actual = pd.Series([100.0, 100.0], index=HOURS)

    result = compare_forecasts(
        actual, {"a": actual + 10, "b": pd.Series([np.nan, 0], index=HOURS)}, NEW_YORK
    )

    assert result["hours"].tolist() == [1, 1]
    with pytest.raises(ValueError, match="no hours to compare"):
        compare_forecasts(actual * np.nan, {"a": actual}, NEW_YORK)


def test_backfill_starts_after_everything_the_model_has_seen() -> None:
    champion = RegisteredModel("1", {"trained_until": "2026-11-30"}, model=None)

    # The forecast for 1 December is made on 30 November, which was used for training.
    assert first_fair_day(champion, safe_lag_hours=48) == date(2026, 12, 2)
    # In Zurich, 30 November is published about a week later.
    assert first_fair_day(champion, safe_lag_hours=192) == date(2026, 12, 8)

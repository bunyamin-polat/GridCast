import numpy as np
import pandas as pd
import pytest

from gridcast.core.metrics import compare_errors, find_slices, score

DAY = pd.Series(["mon", "mon", "tue", "tue"])


def test_scores_of_a_known_example() -> None:
    actual = pd.Series([100.0, 100.0, 200.0, 200.0])
    predicted = pd.Series([110.0, 90.0, 200.0, 240.0])

    result = score(actual, predicted, DAY)

    assert result.mae == 15
    assert result.rmse == pytest.approx(np.sqrt((100 + 100 + 0 + 1600) / 4))
    assert result.mape == pytest.approx((0.1 + 0.1 + 0 + 0.2) / 4)
    assert (result.hours, result.days) == (4, 2)


def test_hours_without_actual_demand_are_skipped() -> None:
    actual = pd.Series([100.0, 100.0, np.nan, np.nan])

    result = score(actual, pd.Series([110.0, 110.0, 0.0, 0.0]), DAY)

    assert (result.mae, result.hours, result.days) == (10, 2, 1)


def test_missing_forecast_is_an_error() -> None:
    actual = pd.Series([100.0, 100.0, 100.0, 100.0])

    with pytest.raises(ValueError, match="1 hours have no forecast"):
        score(actual, pd.Series([100.0, np.nan, 100.0, 100.0]), DAY)


def test_slices_mark_the_right_hours() -> None:
    features = pd.DataFrame(
        {
            "hour": [15, 16, 20, 21],
            "day_of_week": [4, 4, 5, 6],
            "is_holiday": [0, 1, 0, 0],
            "temperature_c": [30, 32, 1, 3],
        }
    )

    slices = find_slices(features, DAY, peak_hours=(16, 17, 18, 19, 20), extreme_share=0.05)

    assert slices["peak hours"].tolist() == [False, True, True, False]
    assert slices["weekend"].tolist() == [False, False, True, True]
    assert slices["holiday"].tolist() == [False, True, False, False]
    # Whole days are marked, and there is always at least one.
    assert slices["hottest days"].tolist() == [True, True, False, False]
    assert slices["coldest days"].tolist() == [False, False, True, True]


def test_a_small_difference_on_few_days_is_a_tie() -> None:
    day = pd.Series(np.repeat(range(20), 24))
    random = np.random.default_rng(1)
    first = pd.Series(100.0, index=day.index)
    by_day = pd.Series(np.repeat(random.normal(0, 40, 20), 24))

    small, large = (compare_errors(first, first + by_day + change, day) for change in (5, 100))

    assert small.is_tie
    assert not large.is_tie
    assert small.low < small.mean < small.high
    assert large.mean - small.mean == pytest.approx(95)

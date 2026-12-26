import pandas as pd
import pytest
from pandera.errors import SchemaError

from gridcast.core.demand import (
    clean_demand,
    clean_recent_demand,
    fill_missing_hours,
    hide_unpublished,
    newest_known_hour,
)
from gridcast.core.quality import DataQualityError

HOURS = pd.date_range("2024-01-01", periods=4, freq="h", tz="UTC", unit="us")


def make_raw(values: list[float | None]) -> pd.DataFrame:
    return pd.DataFrame({"time": HOURS, "demand_mwh": pd.Series(values, dtype=float)})


def clean(raw: pd.DataFrame, max_missing_share: float = 0.5) -> pd.DataFrame:
    return clean_demand(raw, HOURS, 5_000, 45_000, max_missing_share)


@pytest.mark.parametrize("bad", [0, -100, 400_000, None])
def test_impossible_value_is_marked_as_missing(bad: float | None) -> None:
    demand = clean(make_raw([15_000, bad, 16_000, 17_000]))

    assert demand["demand_mwh"].isna().tolist() == [False, True, False, False]


def test_hour_without_a_row_is_rejected() -> None:
    raw = make_raw([15_000, 15_000, 15_000, 15_000]).drop(index=2)

    with pytest.raises(DataQualityError, match="1 hours have no row"):
        clean(raw)


def test_too_many_missing_values_are_rejected() -> None:
    with pytest.raises(DataQualityError, match="demand_mwh is missing in 50.00%"):
        clean(make_raw([0, 0, 15_000, 15_000]), max_missing_share=0.25)


def test_duplicate_hour_is_rejected() -> None:
    raw = make_raw([15_000, 15_000, 15_000, 15_000])

    with pytest.raises(SchemaError, match="duplicate"):
        clean(pd.concat([raw, raw.tail(1)]))


def test_hours_outside_the_period_are_dropped_and_rows_are_sorted() -> None:
    raw = make_raw([1e4, 2e4, 3e4, 4e4])
    later = raw.tail(1).assign(time=HOURS[-1] + pd.Timedelta(hours=1))

    demand = clean(pd.concat([later, raw.iloc[::-1]]))

    assert demand["time"].tolist() == list(HOURS)
    assert demand["demand_mwh"].tolist() == [1e4, 2e4, 3e4, 4e4]


def test_recent_hours_without_a_row_or_value_are_missing_not_an_error() -> None:
    raw = make_raw([15_000, 0, 16_000, 17_000]).drop(index=3)

    demand = clean_recent_demand(raw, HOURS, 5_000, 45_000)

    assert demand["demand_mwh"].isna().tolist() == [False, True, False, True]


def test_demand_is_known_one_hour_after_the_hour_ends() -> None:
    demand = hide_unpublished(make_raw([1e4, 2e4, 3e4, 4e4]), HOURS[3], published_after_hours=2)

    # At 03:00, the hour from 01:00 to 02:00 is the last one published.
    assert demand["demand_mwh"].isna().tolist() == [False, False, True, True]


def test_newest_known_hour_ignores_hours_without_a_value() -> None:
    demand = clean_recent_demand(make_raw([15_000, 16_000, None, None]), HOURS, 5_000, 45_000)

    assert newest_known_hour(demand) == HOURS[1]
    assert newest_known_hour(demand.assign(demand_mwh=float("nan"))) is None


def test_missing_hours_take_the_value_of_the_day_before() -> None:
    hours = pd.date_range("2024-01-01", periods=72, freq="h", tz="UTC", unit="us", name="time")
    values = pd.Series(range(72), dtype=float) + 10_000
    demand = pd.DataFrame({"time": hours, "demand_mwh": values.mask(values.index >= 48)})

    filled = fill_missing_hours(demand, max_hours=24, days_back=[1, 2])

    assert filled["demand_mwh"].tolist()[48:] == values.tolist()[24:48]
    with pytest.raises(DataQualityError, match="24 hours of demand are missing, the limit is 23"):
        fill_missing_hours(demand, max_hours=23, days_back=[1, 2])


def test_zones_are_removed_together_with_the_total() -> None:
    raw = make_raw([15_000, 0, 16_000, None])
    raw["demand_mwh_buffalo"] = [1_500.0, 1_500.0, 1_600.0, 1_700.0]

    recent = clean_recent_demand(raw, HOURS, 5_000, 45_000)
    assert recent["demand_mwh_buffalo"].isna().tolist() == [False, True, False, True]
    assert clean_demand(raw, HOURS, 5_000, 45_000, 0.5).equals(recent)

    # At 03:00, only the first two hours are published.
    known = hide_unpublished(raw, HOURS[3], published_after_hours=2)
    assert known["demand_mwh_buffalo"].isna().tolist() == [False, False, True, True]

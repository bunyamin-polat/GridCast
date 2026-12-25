import pandas as pd
import pytest
from pandera.errors import SchemaError

from gridcast.core.demand import clean_demand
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

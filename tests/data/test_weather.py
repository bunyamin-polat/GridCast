from datetime import date
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest
from pandera.errors import SchemaError, SchemaErrors

from gridcast.core.calendar import forecast_time, hours_in_days
from gridcast.core.quality import DataQualityError
from gridcast.core.weather import choose_newest, clean_weather

HOURS = pd.date_range("2024-02-01", periods=4, freq="h", tz="UTC", unit="us")


def make_raw(**columns: list[float | None]) -> pd.DataFrame:
    values: dict[str, list[float | None]] = {
        "temperature_c": [1, 2, 3, 4],
        "dew_point_c": [0, 0, 0, 0],
        "wind_speed_kmh": [5, 5, 5, 5],
        "cloud_cover_pct": [50, 50, 50, 50],
        "radiation_wm2": [0, 0, 100, 200],
    }
    return pd.DataFrame({"time": HOURS, **(values | columns)}).astype(dict.fromkeys(values, float))


def test_rounding_errors_in_cloud_cover_are_corrected() -> None:
    weather = clean_weather(make_raw(cloud_cover_pct=[-1, 0, 100, 101]), HOURS, HOURS[0], 0)

    assert weather["cloud_cover_pct"].tolist() == [0, 0, 100, 100]


@pytest.mark.parametrize(
    ("column", "bad"),
    [
        ("temperature_c", 86),
        ("wind_speed_kmh", -5),
        ("cloud_cover_pct", 150),
        ("radiation_wm2", 2000),
    ],
)
def test_impossible_weather_is_rejected(column: str, bad: float) -> None:
    with pytest.raises(SchemaError, match=column):
        clean_weather(make_raw(**{column: [bad, 1, 1, 1]}), HOURS, HOURS[0], 0)


def test_gap_in_one_column_is_rejected() -> None:
    with pytest.raises(DataQualityError, match="dew_point_c is missing in 25.00%"):
        clean_weather(make_raw(dew_point_c=[None, 0, 0, 0]), HOURS, HOURS[0], 0.1)


def test_gap_in_the_older_forecasts_is_allowed_and_stays_missing() -> None:
    weather = clean_weather(make_raw(dew_point_c=[None, 0, 0, 0]), HOURS, HOURS[1], 0)

    assert weather["dew_point_c"].isna().tolist() == [True, False, False, False]


def test_other_points_are_checked_too() -> None:
    raw = make_raw().assign(
        temperature_c_buffalo=[-10.0, 0, 0, 0], dew_point_c_buffalo=-12.0, radiation_wm2_buffalo=0.0
    )

    assert "temperature_c_buffalo" in clean_weather(raw, HOURS, HOURS[0], 0, ["buffalo"])
    with pytest.raises(SchemaErrors, match="temperature_c_buffalo"):
        clean_weather(raw, HOURS, HOURS[0], 0)  # columns that nobody asked for
    with pytest.raises(SchemaError, match="temperature_c_buffalo"):
        clean_weather(raw.replace(-10.0, 86.0), HOURS, HOURS[0], 0, ["buffalo"])


NEW_YORK, ZURICH = ZoneInfo("America/New_York"), ZoneInfo("Europe/Zurich")
WINTER, SUMMER = date(2026, 12, 27), date(2026, 7, 5)
CLOCK_CHANGES = date(2026, 3, 8), date(2026, 11, 1), date(2026, 3, 29), date(2026, 10, 25)


def choose(day: date, timezone: ZoneInfo, hours_until_published: float = 7) -> pd.DataFrame:
    """Every value says how many days before it was forecast: 1 or 2."""
    hours = hours_in_days(day, day, timezone)
    columns = ["temperature_c", "temperature_c_buffalo", "radiation_wm2", "radiation_wm2_buffalo"]
    old, new = (pd.DataFrame({"time": hours, **dict.fromkeys(columns, age)}) for age in (2.0, 1.0))
    chosen = choose_newest(old, new, timezone, hours_until_published)
    return chosen.set_index(hours.tz_convert(timezone).hour)


@pytest.mark.parametrize("day", [WINTER, SUMMER, *CLOCK_CHANGES])
@pytest.mark.parametrize("timezone", [NEW_YORK, ZURICH], ids=str)
def test_leakage_newest_weather_was_published_before_the_forecast_time(
    day: date, timezone: ZoneInfo
) -> None:
    chosen = choose(day, timezone)
    made_at = forecast_time(day, timezone)
    assert set(chosen["temperature_c"]) == {1.0, 2.0}

    # Written down in another way than in the code: look for the run behind each value.
    runs = pd.date_range(made_at.floor("D") - pd.Timedelta(days=3), periods=24, freq="6h")
    for column, shift in (("temperature_c", 0), ("radiation_wm2", 1)):
        for hour, age in zip(chosen["time"], chosen[column], strict=True):
            stamp = hour + pd.Timedelta(hours=shift)
            run = runs[runs <= stamp - pd.Timedelta(days=age)].max()
            assert run + pd.Timedelta(hours=7) <= made_at


def test_the_newest_weather_covers_the_first_hours_of_the_day() -> None:
    """In New York, the 06:00 UTC run is out at 10:00. In Zurich, it is only the 00:00 run."""

    def newest_until(day: date, timezone: ZoneInfo, column: str) -> int:
        chosen = choose(day, timezone)[column]
        hours = chosen.index[chosen == 1.0]
        assert hours.tolist() == list(range(len(hours)))  # no gaps
        return len(hours)

    assert newest_until(WINTER, NEW_YORK, "temperature_c") == 7
    assert newest_until(SUMMER, NEW_YORK, "temperature_c") == 8
    assert newest_until(WINTER, ZURICH, "temperature_c") == 7
    # Sunlight has the time stamp of the hour after, so its last hour comes from a later run.
    assert newest_until(WINTER, NEW_YORK, "radiation_wm2") == 6
    assert newest_until(WINTER, NEW_YORK, "radiation_wm2_buffalo") == 6


def test_a_late_source_gives_the_older_forecast() -> None:
    # Nine hours after 06:00 UTC it is 10:00 in New York. One minute more is too late.
    assert (choose(WINTER, NEW_YORK, 9)["temperature_c"] == 1.0).sum() == 7
    assert (choose(WINTER, NEW_YORK, 9 + 1 / 60)["temperature_c"] == 1.0).sum() == 1


def test_a_gap_in_the_newest_weather_is_filled_with_the_older_one() -> None:
    hours = hours_in_days(WINTER, WINTER, NEW_YORK)
    old = pd.DataFrame({"time": hours, "temperature_c": 2.0})
    new = pd.DataFrame({"time": hours, "temperature_c": [np.nan, *[1.0] * 23]})

    chosen = choose_newest(old, new, NEW_YORK, 7)["temperature_c"]

    assert chosen.tolist() == [2.0, *[1.0] * 6, *[2.0] * 17]

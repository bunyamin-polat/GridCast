import pandas as pd
import pytest
from pandera.errors import SchemaError, SchemaErrors

from gridcast.core.quality import DataQualityError
from gridcast.core.weather import clean_weather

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

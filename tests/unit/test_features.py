from datetime import date
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from gridcast.core.calendar import forecast_time, hours_in_days
from gridcast.core.features import (
    FeatureSettings,
    _special_day_features,
    build_features,
    change_temperature,
    is_zone_input,
    shift_temperature,
)
from gridcast.core.quality import DataQualityError

NEW_YORK = ZoneInfo("America/New_York")
SETTINGS = FeatureSettings(
    safe_lag_hours=48,
    demand_lags=(48, 168),
    demand_windows=(24,),
    heating_below_c=12,
    cooling_above_c=17,
    holiday_country="US",
    holiday_subdivision="NY",
    holidays=("Christmas Day",),
)
NORMAL_DAY = date(2025, 6, 11)
CLOCKS_FORWARD = date(2025, 3, 9)
CLOCKS_BACK = date(2025, 11, 2)


def make_tables(day: date) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Demand and weather from two weeks before the day until two days after it."""
    middle = pd.Timestamp(day, tz="UTC")
    time = pd.date_range(
        middle - pd.Timedelta(days=14), middle + pd.Timedelta(days=2), freq="h", unit="us"
    )
    # Every hour has its own value, so reading the wrong hour is always visible.
    demand = pd.DataFrame({"time": time, "demand_mwh": np.arange(len(time), dtype=float)})
    weather = pd.DataFrame(
        {
            "time": time,
            "temperature_c": 20.0,
            "dew_point_c": 10.0,
            "wind_speed_kmh": 5.0,
            "cloud_cover_pct": 50.0,
            "radiation_wm2": 100.0,
        }
    )
    return demand, weather


def build(
    day: date, demand: pd.DataFrame, weather: pd.DataFrame, settings: FeatureSettings = SETTINGS
) -> pd.DataFrame:
    return build_features(demand, weather, hours_in_days(day, day, NEW_YORK), NEW_YORK, settings)


def change_unknown_demand(demand: pd.DataFrame, day: date) -> pd.DataFrame:
    """Replace all demand that is not published yet when the forecast for the day is made."""
    published = demand["time"] + pd.Timedelta(hours=2)  # the hour itself, plus one hour of delay
    unknown = published > forecast_time(day, NEW_YORK)
    assert unknown.any()
    return demand.assign(demand_mwh=demand["demand_mwh"].mask(unknown, -1e9))


DAYS = pytest.mark.parametrize(
    "day",
    [
        NORMAL_DAY,
        CLOCKS_FORWARD,
        CLOCKS_BACK,
        date(2025, 3, 10),  # the forecast is made on the day the clocks change
        date(2025, 11, 3),
    ],
    ids=str,
)


@DAYS
def test_leakage_demand_after_the_forecast_time_changes_nothing(day: date) -> None:
    demand, weather = make_tables(day)

    expected = build(day, demand, weather)
    actual = build(day, change_unknown_demand(demand, day), weather)

    pd.testing.assert_frame_equal(actual, expected)


def test_leakage_check_notices_a_24_hour_lag() -> None:
    # model_copy skips the check of the settings. This proves that the test above can fail.
    leaking = SETTINGS.model_copy(update={"safe_lag_hours": 24, "demand_lags": (24,)})
    demand, weather = make_tables(NORMAL_DAY)

    expected = build(NORMAL_DAY, demand, weather, leaking)
    actual = build(NORMAL_DAY, change_unknown_demand(demand, NORMAL_DAY), weather, leaking)

    assert not actual["demand_lag_24h"].equals(expected["demand_lag_24h"])


@DAYS
def test_leakage_weather_was_forecast_before_the_forecast_time(day: date) -> None:
    made = hours_in_days(day, day, NEW_YORK) - pd.Timedelta(hours=48)

    assert made.max() < forecast_time(day, NEW_YORK)


def test_lag_below_48_hours_is_rejected() -> None:
    with pytest.raises(ValidationError, match="24 hours ago is not known yet"):
        FeatureSettings(**(SETTINGS.model_dump() | {"demand_lags": (24, 48)}))


def test_lag_and_window_read_the_right_hours() -> None:
    demand, weather = make_tables(NORMAL_DAY)
    value = demand.set_index("time")["demand_mwh"]

    row = build(NORMAL_DAY, demand, weather).iloc[0]

    assert row["demand_lag_48h"] == value[row["time"] - pd.Timedelta(hours=48)]
    assert row["demand_lag_168h"] == value[row["time"] - pd.Timedelta(hours=168)]
    # The 24 hours from 71 to 48 hours back. Values rise by one, so the average is the middle.
    assert row["demand_mean_24h"] == row["demand_lag_48h"] - 11.5


@pytest.mark.parametrize(
    ("day", "expected"), [(CLOCKS_FORWARD, 23), (NORMAL_DAY, 24), (CLOCKS_BACK, 25)], ids=str
)
def test_dst_days_give_one_row_per_hour_and_use_local_time(day: date, expected: int) -> None:
    features = build(day, *make_tables(day))

    assert len(features) == expected
    assert features["hour"].iloc[[0, -1]].tolist() == [0, 23]
    assert features["day_of_week"].unique().tolist() == [day.weekday()]


def test_only_chosen_holidays_are_flagged() -> None:
    christmas, veterans_day = date(2025, 12, 25), date(2025, 11, 11)

    assert build(christmas, *make_tables(christmas))["is_holiday"].eq(1).all()
    assert build(veterans_day, *make_tables(veterans_day))["is_holiday"].eq(0).all()


def test_misspelled_holiday_is_rejected() -> None:
    settings = SETTINGS.model_copy(update={"holidays": ("Xmas",)})

    with pytest.raises(ValueError, match="unknown holidays: \\['Xmas'\\]"):
        build(NORMAL_DAY, *make_tables(NORMAL_DAY), settings)


@pytest.mark.parametrize(
    ("temperature", "heating", "cooling"), [(2, 10, 0), (15, 0, 0), (27, 0, 10)]
)
def test_heating_and_cooling_degrees(temperature: float, heating: float, cooling: float) -> None:
    demand, weather = make_tables(NORMAL_DAY)

    features = build(NORMAL_DAY, demand, weather.assign(temperature_c=float(temperature)))

    assert features["heating_degrees"].eq(heating).all()
    assert features["cooling_degrees"].eq(cooling).all()


def test_average_temperature_covers_the_24_hours_up_to_the_target() -> None:
    demand, weather = make_tables(NORMAL_DAY)
    weather["temperature_c"] = np.arange(len(weather), dtype=float)

    features = build(NORMAL_DAY, demand, weather)

    # Values rise by one every hour, so the average is 11.5 below the last one.
    assert (features["temperature_c"] - features["temperature_mean_24h"]).eq(11.5).all()


def test_missing_demand_value_gives_a_missing_lag() -> None:
    demand, weather = make_tables(NORMAL_DAY)
    first = hours_in_days(NORMAL_DAY, NORMAL_DAY, NEW_YORK)[0]
    demand.loc[demand["time"] == first - pd.Timedelta(hours=48), "demand_mwh"] = np.nan

    features = build(NORMAL_DAY, demand, weather)

    assert features["demand_lag_48h"].isna().tolist() == [True] + [False] * 23
    assert features["demand_mean_24h"].notna().all()


def test_missing_history_is_an_error() -> None:
    demand, weather = make_tables(NORMAL_DAY)

    with pytest.raises(DataQualityError, match="hours have no row"):
        build(NORMAL_DAY, demand.iloc[24 * 10 :], weather)


def test_changing_the_features_equals_changing_the_weather() -> None:
    demand, weather = make_tables(NORMAL_DAY)
    weather["temperature_c_buffalo"] = np.arange(len(weather), dtype=float)
    warmer = weather.assign(
        temperature_c=weather["temperature_c"] + 5,
        temperature_c_buffalo=weather["temperature_c_buffalo"] + 5,
    )

    expected = build(NORMAL_DAY, demand, warmer)
    actual = change_temperature(build(NORMAL_DAY, demand, weather), 5, SETTINGS)

    pd.testing.assert_frame_equal(actual, expected)


def test_colder_air_cannot_hold_more_water_than_possible() -> None:
    """The dew point says how much water is in the air. It is never above the temperature."""
    demand, weather = make_tables(NORMAL_DAY)
    weather = weather.assign(
        temperature_c=20.0, dew_point_c=12.0, temperature_c_buffalo=15.0, dew_point_c_buffalo=14.0
    )
    features = build(NORMAL_DAY, demand, weather)

    def dew_points(degrees: float) -> list[float]:
        changed = change_temperature(features, degrees, SETTINGS)
        # The same question, asked before the features are built.
        same = build(NORMAL_DAY, demand, shift_temperature(weather, degrees))
        pd.testing.assert_frame_equal(changed, same)
        return changed[["dew_point_c", "dew_point_c_buffalo"]].iloc[0].tolist()

    assert dew_points(5) == [12, 14]  # warmer air keeps its water
    assert dew_points(-5) == [12, 10]  # in Buffalo, a part of it becomes rain or fog
    assert dew_points(-10) == [10, 5]


def test_a_missing_dew_point_stays_missing() -> None:
    """Forecasts from before 2024 have none. The training data also goes through this function."""
    weather = pd.DataFrame({"temperature_c": [20.0, 20.0], "dew_point_c": [np.nan, 12.0]})

    for degrees in (0, -10):
        assert shift_temperature(weather, degrees)["dew_point_c"].isna().tolist() == [True, False]
    pd.testing.assert_frame_equal(shift_temperature(weather, 0), weather)


def test_every_point_gets_its_own_average_temperature() -> None:
    demand, weather = make_tables(NORMAL_DAY)
    weather["temperature_c_buffalo"] = np.arange(len(weather), dtype=float)

    features = build(NORMAL_DAY, demand, weather)

    difference = features["temperature_c_buffalo"] - features["temperature_mean_24h_buffalo"]
    assert difference.eq(11.5).all()
    assert features["temperature_mean_24h"].eq(20).all()


def test_sunlight_is_the_average_of_all_points() -> None:
    demand, weather = make_tables(NORMAL_DAY)
    weather["radiation_wm2_buffalo"] = np.arange(len(weather), dtype=float)
    at = weather.set_index("time")["radiation_wm2_buffalo"]

    features = build(NORMAL_DAY, demand, weather)

    expected = (100 + at.loc[features["time"]].to_numpy()) / 2
    assert features["radiation_mean"].tolist() == expected.tolist()
    # A model for single zones also needs the value of each point.
    assert features["radiation_wm2_buffalo"].tolist() == at.loc[features["time"]].tolist()


def test_one_weather_point_has_no_second_column_for_sunlight() -> None:
    features = build(NORMAL_DAY, *make_tables(NORMAL_DAY))

    assert "radiation_mean" in features
    assert "radiation_wm2" not in features


@DAYS
def test_leakage_demand_of_a_zone_is_as_old_as_the_total(day: date) -> None:
    demand, weather = make_tables(day)
    demand["demand_mwh_buffalo"] = demand["demand_mwh"] * 2

    expected = build(day, demand, weather)
    changed = change_unknown_demand(demand, day)
    changed["demand_mwh_buffalo"] = changed["demand_mwh"] * 2
    actual = build(day, changed, weather)

    pd.testing.assert_frame_equal(actual, expected)
    assert (expected["demand_lag_48h_buffalo"] == 2 * expected["demand_lag_48h"]).all()
    assert is_zone_input("demand_lag_48h_buffalo")
    assert not is_zone_input("demand_lag_48h")


ZURICH = SETTINGS.model_copy(
    update={
        "safe_lag_hours": 192,
        "demand_lags": (336,),
        "demand_windows": (168,),
        "holiday_country": "CH",
        "holiday_subdivision": "ZH",
        "special_days": {"holiday": ("01-02",), "festival": ("2025-04-28",)},
    }
)


@DAYS
def test_leakage_with_a_source_that_is_a_week_late(day: date) -> None:
    demand, weather = make_tables(day)
    earlier = pd.date_range(
        demand["time"].min() - pd.Timedelta(days=14),
        demand["time"].min(),
        freq="h",
        inclusive="left",
        unit="us",
    )
    older = pd.DataFrame({"time": earlier, "demand_mwh": np.arange(len(earlier)) + 9_000.0})
    demand = pd.concat([older, demand], ignore_index=True)
    # An hour is only known 154 hours after it starts.
    unknown = demand["time"] + pd.Timedelta(hours=154) > forecast_time(day, NEW_YORK)
    changed = demand.assign(demand_mwh=demand["demand_mwh"].mask(unknown, -1e9))

    pd.testing.assert_frame_equal(
        build(day, changed, weather, ZURICH), build(day, demand, weather, ZURICH)
    )


def test_special_days_of_one_year_and_of_every_year() -> None:
    def flags(day: date) -> tuple[int, int]:
        hours = hours_in_days(day, day, NEW_YORK)
        found = _special_day_features(hours.tz_convert(NEW_YORK), ZURICH)
        return found["is_holiday"].min().item(), found["is_festival"].min().item()

    assert flags(date(2025, 1, 2)) == flags(date(2031, 1, 2)) == (1, 0)
    assert flags(date(2025, 4, 28)) == (0, 1)
    assert flags(date(2026, 4, 28)) == (0, 0)


def test_special_day_that_does_not_exist_is_rejected() -> None:
    with pytest.raises(ValidationError, match="festival: 2025-04-31 is not a day"):
        FeatureSettings(**(ZURICH.model_dump() | {"special_days": {"festival": ("2025-04-31",)}}))

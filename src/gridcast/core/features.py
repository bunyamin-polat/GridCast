"""Builds the model inputs. Training, the daily run and the API all use this one function.

The forecast for a day is made at 10:00 the day before. Every feature must be known by then.
"""

import re
from calendar import isleap
from collections.abc import Iterator
from datetime import date
from typing import Self
from zoneinfo import ZoneInfo

import holidays
import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from gridcast.core.quality import select_hours

# The last hour we forecast starts 38 hours after 10:00, and demand appears some time later. Even
# with the fastest source, nothing newer than this is known, also when the clocks change.
SHORTEST_SAFE_LAG_HOURS = 48

TEMPERATURE_WINDOW_HOURS = 24

# Columns for other points start in the same way, such as temperature_c_buffalo.
TEMPERATURE = "temperature_c"
AVERAGE_TEMPERATURE = "temperature_mean_24h"
DEW_POINT = "dew_point_c"
RADIATION = "radiation_wm2"

# Inputs that only a model for single zones needs, such as demand_lag_48h_buffalo.
_ZONE_INPUT = re.compile(rf"^(demand_[a-z]+_\d+h_|{RADIATION})")


class FeatureSettings(BaseModel):
    """Which inputs a region uses."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # Demand from this many hours ago is always published when the forecast is made.
    safe_lag_hours: int = Field(ge=SHORTEST_SAFE_LAG_HOURS)
    demand_lags: tuple[int, ...] = Field(min_length=1)
    demand_windows: tuple[int, ...]
    heating_below_c: float
    cooling_above_c: float
    holiday_country: str
    holiday_subdivision: str
    holidays: tuple[str, ...]
    # More days on which people use less, as "12-24" for every year or "2025-04-28" for one year.
    # "holiday" adds to is_holiday. Any other name becomes its own feature, such as is_quiet.
    special_days: dict[str, tuple[str, ...]] = {}

    @model_validator(mode="after")
    def _check_lags_are_known(self) -> Self:
        for lag in self.demand_lags:
            if lag < self.safe_lag_hours:
                raise ValueError(
                    f"demand from {lag} hours ago is not known yet when the forecast is made, "
                    f"use at least {self.safe_lag_hours}"
                )
        return self

    @field_validator("special_days")
    @classmethod
    def _check_days(cls, groups: dict[str, tuple[str, ...]]) -> dict[str, tuple[str, ...]]:
        for name, days in groups.items():
            for day in days:
                # 2024 has a 29 February, so every day of the year is accepted.
                try:
                    date.fromisoformat(day if len(day) > 5 else f"2024-{day}")
                except ValueError as error:
                    raise ValueError(f"{name}: {day} is not a day") from error
        return groups

    @property
    def longest_look_back_hours(self) -> int:
        """How far back the oldest demand is that a feature needs."""
        windows = (self.safe_lag_hours + window - 1 for window in self.demand_windows)
        return max(*self.demand_lags, *windows, 0)


def build_features(
    demand: pd.DataFrame,
    weather: pd.DataFrame,
    hours: pd.DatetimeIndex,
    timezone: ZoneInfo,
    settings: FeatureSettings,
) -> pd.DataFrame:
    """Return one row of features for each hour we want to forecast.

    A missing demand value gives a missing feature. Each model decides how to handle that.
    """
    parts = [
        _calendar_features(hours, timezone, settings),
        _weather_features(weather, hours, settings),
        _demand_features(demand, hours, settings),
    ]
    return pd.concat(parts, axis="columns", sort=False).rename_axis("time").reset_index()


def is_zone_input(name: str) -> bool:
    """Tell whether a feature describes one zone in more detail than a model for the total needs."""
    return _ZONE_INPUT.match(name) is not None


def _calendar_features(
    hours: pd.DatetimeIndex, timezone: ZoneInfo, settings: FeatureSettings
) -> pd.DataFrame:
    # People follow the local clock, so these come from local time, not UTC.
    local = hours.tz_convert(timezone)
    return pd.DataFrame(
        {
            "hour": local.hour,
            "day_of_week": local.day_of_week,
            "month": local.month,
            **_special_day_features(local, settings),
        },
        index=hours,
    )


def _special_day_features(
    local: pd.DatetimeIndex, settings: FeatureSettings
) -> dict[str, np.ndarray]:
    years = sorted(set(local.year))
    calendar = holidays.country_holidays(
        settings.holiday_country,
        subdiv=settings.holiday_subdivision,
        years=years,
        observed=False,
        language="en_US",
    )
    unknown = set(settings.holidays) - set(calendar.values())
    if unknown:
        raise ValueError(f"unknown holidays: {sorted(unknown)}")

    groups = {"holiday": {day for day, name in calendar.items() if name in settings.holidays}}
    for group, days in settings.special_days.items():
        groups.setdefault(group, set()).update(
            date.fromisoformat(day) for day in _with_years(days, years)
        )
    return {
        f"is_{group}": np.array([day in days for day in local.date], dtype=int)
        for group, days in groups.items()
    }


def _with_years(days: tuple[str, ...], years: list[int]) -> Iterator[str]:
    for day in days:
        if len(day) > 5:
            yield day
        else:
            yield from (f"{year}-{day}" for year in years if day != "02-29" or isleap(year))


def _weather_features(
    weather: pd.DataFrame, hours: pd.DatetimeIndex, settings: FeatureSettings
) -> pd.DataFrame:
    # The day before is needed for the average temperature.
    with_history = pd.date_range(
        hours.min() - pd.Timedelta(hours=TEMPERATURE_WINDOW_HOURS - 1), hours.max(), freq="h"
    )
    weather = select_hours(weather, with_history).set_index("time")
    # On a sunny day, solar panels on roofs cover part of the use, so the grid sees less of it.
    # The panels are spread over the region, so one average for all points is enough.
    sunlight = weather.filter(like=RADIATION)
    weather = weather.assign(radiation_mean=sunlight.mean(axis=1))
    if sunlight.shape[1] == 1:
        weather = weather.drop(columns=RADIATION)  # the same as the average
    # Buildings heat up and cool down slowly, so the hours before matter too.
    temperature = weather.filter(like=TEMPERATURE)
    average = temperature.rolling(
        TEMPERATURE_WINDOW_HOURS, min_periods=TEMPERATURE_WINDOW_HOURS // 2
    ).mean()
    average.columns = average.columns.str.replace(TEMPERATURE, AVERAGE_TEMPERATURE)
    weather = pd.concat([weather, average], axis="columns", sort=False)

    return _add_degrees(weather.reindex(hours), settings)


def change_temperature(
    features: pd.DataFrame, degrees: float, settings: FeatureSettings
) -> pd.DataFrame:
    """Return the same features for a day that is warmer or colder all day, and the day before."""
    return _add_degrees(shift_temperature(features, degrees), settings)


def shift_temperature(table: pd.DataFrame, degrees: float) -> pd.DataFrame:
    """Make the weather of every point warmer or colder. Works for weather and for features.

    Cold air holds less water. The dew point cannot be above the temperature, so it goes down with
    it. Without this, the model would get weather that does not exist.
    """
    changed = table.copy()
    kinds = (TEMPERATURE, AVERAGE_TEMPERATURE)
    changed[[name for name in table if name.startswith(kinds)]] += degrees
    for name in table:
        if name.startswith(DEW_POINT):
            temperature = changed[name.replace(DEW_POINT, TEMPERATURE)]
            changed[name] = changed[name].mask(changed[name] > temperature, temperature)
    return changed


def _add_degrees(features: pd.DataFrame, settings: FeatureSettings) -> pd.DataFrame:
    temperature = features["temperature_c"]
    # Demand rises on both sides of a mild temperature. Two separate features let a linear
    # model learn a different slope for each side.
    features["heating_degrees"] = (settings.heating_below_c - temperature).clip(lower=0)
    features["cooling_degrees"] = (temperature - settings.cooling_above_c).clip(lower=0)
    return features


def _demand_features(
    demand: pd.DataFrame, hours: pd.DatetimeIndex, settings: FeatureSettings
) -> pd.DataFrame:
    history = pd.date_range(
        hours.min() - pd.Timedelta(hours=settings.longest_look_back_hours),
        hours.max() - pd.Timedelta(hours=settings.safe_lag_hours),
        freq="h",
    )
    # Values after the last safe hour are never read, even if the table holds them.
    table = select_hours(demand, history).set_index("time")
    table = table.reindex(pd.date_range(history[0], hours.max(), freq="h"))

    features = {}
    # The whole region, and each zone when the table has them, such as demand_mwh_buffalo.
    for column in table:
        past, zone = table[column], column.removeprefix("demand_mwh")
        for lag in settings.demand_lags:
            features[f"demand_lag_{lag}h{zone}"] = past.shift(lag)
        for window in settings.demand_windows:
            # The window ends at the newest hour that is always known. Half of it must have values.
            average = past.rolling(window, min_periods=window // 2).mean()
            features[f"demand_mean_{window}h{zone}"] = average.shift(settings.safe_lag_hours)
    return pd.DataFrame(features).reindex(hours)

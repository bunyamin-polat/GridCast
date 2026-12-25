"""Builds the model inputs. Training, the daily run and the API all use this one function.

The forecast for a day is made at 10:00 the day before. Every feature must be known by then.
"""

from typing import Self
from zoneinfo import ZoneInfo

import holidays
import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, model_validator

from gridcast.core.quality import select_hours

# The last hour we forecast starts 38 hours after 10:00, and demand appears about an hour late.
# 48 hours back is always known, also on days when the clocks change.
SAFE_LAG_HOURS = 48

TEMPERATURE_WINDOW_HOURS = 24

# Columns for other points start in the same way, such as temperature_c_buffalo.
TEMPERATURE = "temperature_c"
AVERAGE_TEMPERATURE = "temperature_mean_24h"


class FeatureSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    demand_lags: tuple[int, ...]
    demand_windows: tuple[int, ...]
    heating_below_c: float
    cooling_above_c: float
    holidays: tuple[str, ...]

    @model_validator(mode="after")
    def _check_lags_are_known(self) -> Self:
        for lag in self.demand_lags:
            if lag < SAFE_LAG_HOURS:
                raise ValueError(
                    f"demand from {lag} hours ago is not known yet when the forecast is made, "
                    f"use at least {SAFE_LAG_HOURS}"
                )
        return self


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
            "is_holiday": _is_holiday(local, settings.holidays),
        },
        index=hours,
    )


def _is_holiday(local: pd.DatetimeIndex, names: tuple[str, ...]) -> np.ndarray:
    years = sorted(set(local.year))
    calendar = holidays.country_holidays("US", subdiv="NY", years=years, observed=False)
    unknown = set(names) - set(calendar.values())
    if unknown:
        raise ValueError(f"unknown holidays: {sorted(unknown)}")
    days = {day for day, name in calendar.items() if name in names}
    return np.array([day in days for day in local.date], dtype=int)


def _weather_features(
    weather: pd.DataFrame, hours: pd.DatetimeIndex, settings: FeatureSettings
) -> pd.DataFrame:
    # The day before is needed for the average temperature.
    with_history = pd.date_range(
        hours.min() - pd.Timedelta(hours=TEMPERATURE_WINDOW_HOURS - 1), hours.max(), freq="h"
    )
    weather = select_hours(weather, with_history).set_index("time")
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
    changed = features.copy()
    kinds = (TEMPERATURE, AVERAGE_TEMPERATURE)
    changed[[name for name in features if name.startswith(kinds)]] += degrees
    return _add_degrees(changed, settings)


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
    longest = max(
        *settings.demand_lags, *(SAFE_LAG_HOURS + window - 1 for window in settings.demand_windows)
    )
    history = pd.date_range(
        hours.min() - pd.Timedelta(hours=longest),
        hours.max() - pd.Timedelta(hours=SAFE_LAG_HOURS),
        freq="h",
    )
    # Values after the last safe hour are never read, even if the table holds them.
    past = select_hours(demand, history).set_index("time")["demand_mwh"]
    past = past.reindex(pd.date_range(history[0], hours.max(), freq="h"))

    features = {f"demand_lag_{lag}h": past.shift(lag) for lag in settings.demand_lags}
    for window in settings.demand_windows:
        # The window ends 48 hours before the target. Half of its hours must have a value.
        average = past.rolling(window, min_periods=window // 2).mean()
        features[f"demand_mean_{window}h"] = average.shift(SAFE_LAG_HOURS)
    return pd.DataFrame(features).reindex(hours)

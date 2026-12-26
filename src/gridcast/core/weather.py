"""Cleans hourly weather forecasts, and chooses which forecast of an hour we use."""

from collections.abc import Iterable
from zoneinfo import ZoneInfo

import pandas as pd

from gridcast.core.calendar import forecast_time
from gridcast.core.features import RADIATION
from gridcast.core.quality import check_missing, select_hours
from gridcast.core.schemas import weather_schema


def clean_weather(
    raw: pd.DataFrame,
    hours: pd.DatetimeIndex,
    complete_from: pd.Timestamp,
    max_missing_share: float,
    other_points: Iterable[str] = (),
) -> pd.DataFrame:
    """Return one checked row for each of the given hours.

    Older forecasts are incomplete in the source. Missing values only count from `complete_from`.
    """
    weather = select_hours(raw, hours)
    # Rounding in the source gives cloud cover of -1 and 101. Anything further out is an error.
    weather["cloud_cover_pct"] = weather["cloud_cover_pct"].replace({-1: 0, 101: 100})
    check_missing(weather[weather["time"] >= complete_from], max_missing_share)
    return weather_schema(other_points).validate(weather)


def choose_newest(
    two_days_before: pd.DataFrame,
    one_day_before: pd.DataFrame,
    timezone: ZoneInfo,
    published_after_hours: float,
) -> pd.DataFrame:
    """Use the forecast from one day before where it was already published at 10:00.

    The weather model starts every 6 hours, at 00:00, 06:00, 12:00 and 18:00 UTC. "One day before"
    is the last start at least 24 hours before the time stamp. For the first hours of tomorrow,
    that start is early enough. For the rest of the day it is not, and the older forecast stays.
    """
    time = pd.DatetimeIndex(two_days_before["time"])
    days = pd.Series(time.tz_convert(timezone).date)
    our_time = days.map({day: forecast_time(day, timezone) for day in set(days)})

    chosen = two_days_before.copy()
    for column in two_days_before.columns.drop("time"):
        # The sunlight of an hour has the time stamp of the hour after it.
        stamp = time + pd.Timedelta(hours=1) if column.startswith(RADIATION) else time
        published = stamp.floor("6h") + pd.Timedelta(hours=published_after_hours - 24)
        newest = one_day_before[column].where(published <= pd.DatetimeIndex(our_time))
        chosen[column] = newest.fillna(two_days_before[column])
    return chosen

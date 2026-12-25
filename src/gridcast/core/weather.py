"""Cleans hourly weather forecasts."""

from collections.abc import Iterable

import pandas as pd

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

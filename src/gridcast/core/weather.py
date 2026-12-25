"""Cleans hourly weather forecasts."""

import pandas as pd

from gridcast.core.quality import check_missing, select_hours
from gridcast.core.schemas import WEATHER


def clean_weather(
    raw: pd.DataFrame, hours: pd.DatetimeIndex, max_missing_share: float
) -> pd.DataFrame:
    """Return one checked row for each of the given hours."""
    weather = select_hours(raw, hours)
    # Rounding in the source gives cloud cover of -1 and 101. Anything further out is an error.
    weather["cloud_cover_pct"] = weather["cloud_cover_pct"].replace({-1: 0, 101: 100})
    check_missing(weather, max_missing_share)
    return WEATHER.validate(weather)

"""Turns local days into hours in UTC."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd


def hours_in_days(first: date, last: date, timezone: ZoneInfo) -> pd.DatetimeIndex:
    """Return the start of every hour from the first to the last local day, in UTC.

    A day has 23 or 25 hours when the clocks change, so we count between two midnights.
    """
    start = datetime.combine(first, time(), tzinfo=timezone)
    end = datetime.combine(last + timedelta(days=1), time(), tzinfo=timezone)
    hours = pd.date_range(
        pd.Timestamp(start).tz_convert("UTC"),
        pd.Timestamp(end).tz_convert("UTC"),
        freq="h",
        inclusive="left",
        name="time",
    )
    return hours.as_unit("us")

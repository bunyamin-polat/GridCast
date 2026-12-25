"""Compares forecasts with the demand that really happened."""

from zoneinfo import ZoneInfo

import pandas as pd

TOTAL = "all"


def compare_forecasts(
    actual: pd.Series, forecasts: dict[str, pd.Series], timezone: ZoneInfo
) -> pd.DataFrame:
    """Return the average error of each forecast per week, and for all weeks together.

    Only hours with a value from every forecast count, so all of them face the same hours.
    """
    table = pd.DataFrame({"actual": actual, **forecasts}).loc[actual.index].dropna()
    if table.empty:
        raise ValueError("there are no hours to compare")
    errors = table[list(forecasts)].sub(table["actual"], axis="index").abs()

    local = table.index.tz_convert(timezone)
    # The Monday of each week, as a date that is easy to read.
    week = (local - pd.to_timedelta(local.day_of_week, unit="D")).strftime("%Y-%m-%d")
    weekly = errors.groupby(week).mean()
    weekly.insert(0, "hours", errors.groupby(week).size())
    total = pd.DataFrame({"hours": len(errors), **errors.mean()}, index=[TOTAL])
    return pd.concat([weekly, total]).rename_axis("week").reset_index()

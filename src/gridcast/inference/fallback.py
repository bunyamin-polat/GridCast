"""The forecast we use when the model cannot run."""

from math import ceil

import pandas as pd

from gridcast.core.quality import DataQualityError

HOURS_PER_WEEK = 168
WEEKS_TO_TRY = 3


def naive_forecast(demand: pd.DataFrame, hours: pd.DatetimeIndex, safe_lag_hours: int) -> pd.Series:
    """Same hour in the newest week that is known. Where that is missing, go back further.

    It only needs old demand: no weather, no model and no other service.
    """
    known = demand.set_index("time")["demand_mwh"]
    forecast = pd.Series(float("nan"), index=hours)
    first = ceil(safe_lag_hours / HOURS_PER_WEEK)
    for week in range(first, first + WEEKS_TO_TRY):
        earlier = known.reindex(hours - pd.Timedelta(weeks=week))
        forecast = forecast.fillna(pd.Series(earlier.to_numpy(), index=hours))
    if forecast.isna().any():
        raise DataQualityError(f"{forecast.isna().sum()} hours have no demand in earlier weeks")
    return forecast

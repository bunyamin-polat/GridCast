"""The forecast we use when the model cannot run."""

import pandas as pd

from gridcast.core.quality import DataQualityError

WEEKS_BACK = 3


def naive_forecast(demand: pd.DataFrame, hours: pd.DatetimeIndex) -> pd.Series:
    """Same hour last week. Where that is missing, go back one more week, up to three.

    It only needs old demand: no weather, no model and no other service.
    """
    known = demand.set_index("time")["demand_mwh"]
    forecast = pd.Series(float("nan"), index=hours)
    for week in range(1, WEEKS_BACK + 1):
        earlier = known.reindex(hours - pd.Timedelta(weeks=week))
        forecast = forecast.fillna(pd.Series(earlier.to_numpy(), index=hours))
    if forecast.isna().any():
        raise DataQualityError(f"{forecast.isna().sum()} hours have no demand in earlier weeks")
    return forecast

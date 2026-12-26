"""The forecast we use when the model cannot run."""

from math import ceil

import pandas as pd

from gridcast.core.quality import DataQualityError
from gridcast.training.baseline import HOURS_PER_WEEK, LAG, SeasonalNaive

WEEKS_TO_TRY = 3


def naive_forecast(demand: pd.DataFrame, hours: pd.DatetimeIndex, safe_lag_hours: int) -> pd.Series:
    """Same hour in the newest week that is known. Where that is missing, go back further.

    It only needs old demand: no weather, no model and no other service.
    """
    known = demand.set_index("time")["demand_mwh"]
    first = ceil(safe_lag_hours / HOURS_PER_WEEK)
    lags = [week * HOURS_PER_WEEK for week in range(first, first + WEEKS_TO_TRY)]
    earlier = {f"{LAG}{lag}h": known.reindex(hours - pd.Timedelta(hours=lag)) for lag in lags}
    table = pd.DataFrame({name: values.to_numpy() for name, values in earlier.items()}, hours)
    forecast = SeasonalNaive().predict(table).rename(None)
    if forecast.isna().any():
        raise DataQualityError(f"{forecast.isna().sum()} hours have no demand in earlier weeks")
    return forecast

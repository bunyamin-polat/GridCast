"""Cleans hourly demand."""

import pandas as pd

from gridcast.core.quality import check_missing, select_hours
from gridcast.core.schemas import DEMAND


def clean_demand(
    raw: pd.DataFrame,
    hours: pd.DatetimeIndex,
    min_mwh: float,
    max_mwh: float,
    max_missing_share: float,
) -> pd.DataFrame:
    """Return one row for each of the given hours, with impossible values marked as missing.

    Missing values stay missing: a made-up number would look like real demand later on.
    """
    demand = select_hours(raw, hours)
    plausible = demand["demand_mwh"].between(min_mwh, max_mwh)
    demand["demand_mwh"] = demand["demand_mwh"].where(plausible)
    check_missing(demand, max_missing_share)
    return DEMAND.validate(demand)

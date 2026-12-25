"""Cleans hourly demand and checks that it is complete."""

import pandas as pd

from gridcast.core.schemas import DEMAND


class DemandDataError(ValueError):
    """The demand data is not good enough to use."""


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
    absent = hours.difference(pd.DatetimeIndex(raw["time"]))
    if len(absent) > 0:
        raise DemandDataError(f"{len(absent)} hours have no row, the first is {absent[0]}")

    demand = raw[raw["time"].isin(hours)].sort_values("time", ignore_index=True)
    plausible = demand["demand_mwh"].between(min_mwh, max_mwh)
    demand["demand_mwh"] = demand["demand_mwh"].where(plausible)

    missing_share = demand["demand_mwh"].isna().mean()
    if missing_share > max_missing_share:
        raise DemandDataError(
            f"{missing_share:.2%} of hours are missing, the limit is {max_missing_share:.2%}"
        )
    return DEMAND.validate(demand)

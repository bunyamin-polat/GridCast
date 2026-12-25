"""Cleans hourly demand."""

import pandas as pd

from gridcast.core.quality import DataQualityError, check_missing, select_hours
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


# EIA publishes an hour about one hour after it ends.
PUBLISHED_AFTER = pd.Timedelta(hours=2)


def clean_recent_demand(
    raw: pd.DataFrame, hours: pd.DatetimeIndex, min_mwh: float, max_mwh: float
) -> pd.DataFrame:
    """Return one row for each hour. Hours that are not published yet are missing, not an error."""
    values = raw.drop_duplicates("time").set_index("time")["demand_mwh"].reindex(hours)
    values = values.where(values.between(min_mwh, max_mwh))
    return DEMAND.validate(values.rename_axis("time").reset_index())


def hide_unpublished(demand: pd.DataFrame, moment: pd.Timestamp) -> pd.DataFrame:
    """Remove the demand that was not known at the given moment."""
    known = demand["time"] + PUBLISHED_AFTER <= moment
    return demand.assign(demand_mwh=demand["demand_mwh"].where(known))


def fill_missing_hours(demand: pd.DataFrame, max_hours: int) -> pd.DataFrame:
    """Fill missing hours with the same hour one or two days earlier.

    This is only for making a forecast, never for training. The model reacts badly to a whole
    missing day: in our 2025 check the MAE rose from 615 to 1,072. With this guess it was 662.
    """
    values = demand.set_index("time")["demand_mwh"]
    missing = int(values.isna().sum())
    if missing > max_hours:
        raise DataQualityError(f"{missing} hours of demand are missing, the limit is {max_hours}")
    filled = values.fillna(values.shift(24)).fillna(values.shift(48))
    return filled.reset_index()

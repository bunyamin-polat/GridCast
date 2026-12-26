"""Cleans hourly demand.

A table can also have the demand of each zone. What happens to the total happens to the whole row,
so the zones always add up to the total.
"""

from collections.abc import Iterable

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
    demand = select_hours(raw, hours).set_index("time")
    plausible = demand["demand_mwh"].between(min_mwh, max_mwh)
    demand = demand.where(plausible).reset_index()
    check_missing(demand, max_missing_share)
    return DEMAND.validate(demand)


def clean_recent_demand(
    raw: pd.DataFrame, hours: pd.DatetimeIndex, min_mwh: float, max_mwh: float
) -> pd.DataFrame:
    """Return one row for each hour. Hours that are not published yet are missing, not an error."""
    values = raw.drop_duplicates("time").set_index("time").reindex(hours)
    values = values.where(values["demand_mwh"].between(min_mwh, max_mwh))
    return DEMAND.validate(values.rename_axis("time").reset_index())


def newest_known_hour(demand: pd.DataFrame) -> pd.Timestamp | None:
    """Return the start of the newest hour that has a value."""
    newest = demand.loc[demand["demand_mwh"].notna(), "time"].max()
    return None if pd.isna(newest) else newest


def hide_unpublished(
    demand: pd.DataFrame, moment: pd.Timestamp, published_after_hours: int
) -> pd.DataFrame:
    """Remove the demand that was not known at the given moment.

    An hour is known this many hours after it starts.
    """
    values = demand.set_index("time")
    known = values.index + pd.Timedelta(hours=published_after_hours) <= moment
    return values.where(pd.Series(known, index=values.index)).reset_index()


def fill_missing_hours(
    demand: pd.DataFrame, max_hours: int, days_back: Iterable[int]
) -> pd.DataFrame:
    """Fill missing hours with the same hour some days earlier. The first match is used.

    This is only for making a forecast, never for training. The model reacts badly to a whole
    missing day: in New York in 2025 the MAE rose from 615 to 1,072. With the day before it was 662.
    """
    values = demand.set_index("time")
    missing = int(values["demand_mwh"].isna().sum())
    if missing > max_hours:
        raise DataQualityError(f"{missing} hours of demand are missing, the limit is {max_hours}")
    filled = values
    for days in days_back:
        filled = filled.fillna(values.shift(24 * days))
    return filled.reset_index()

"""Checks that every hourly table must pass."""

import hashlib

import pandas as pd


class DataQualityError(ValueError):
    """The data is not good enough to use."""


def select_hours(table: pd.DataFrame, hours: pd.DatetimeIndex) -> pd.DataFrame:
    """Keep only the given hours, in order. Fail if one of them has no row."""
    absent = hours.difference(pd.DatetimeIndex(table["time"]))
    if len(absent) > 0:
        raise DataQualityError(f"{len(absent)} hours have no row, the first is {absent[0]}")
    return table[table["time"].isin(hours)].sort_values("time", ignore_index=True)


def check_missing(table: pd.DataFrame, max_share: float) -> None:
    """Fail if a column has too many missing values."""
    if table.empty:
        raise DataQualityError("there are no hours to check")
    for column, share in table.isna().mean().items():
        if share > max_share:
            raise DataQualityError(
                f"{column} is missing in {share:.2%} of hours, the limit is {max_share:.2%}"
            )


def fingerprint(*tables: pd.DataFrame) -> str:
    """Return a short code that changes when any value in the tables changes."""
    digest = hashlib.sha256()
    for table in tables:
        digest.update(",".join(table.columns).encode())
        digest.update(pd.util.hash_pandas_object(table, index=False).to_numpy().tobytes())
    return digest.hexdigest()[:16]

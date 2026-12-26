"""Measures how far forecasts are from actual demand."""

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Scores:
    """All errors are in MWh, except `mape`, which is a share of actual demand."""

    mae: float  # average error, the main metric
    rmse: float  # like MAE, but large errors count more
    mape: float
    p90: float  # nine out of ten errors are smaller than this
    hours: int
    days: int


def score(actual: pd.Series, predicted: pd.Series, day: pd.Series) -> Scores:
    """Compare a forecast with actual demand. Hours without an actual value are skipped."""
    known = actual.notna()
    if not known.any():
        raise ValueError("there is no actual demand to compare with")
    if predicted[known].isna().any():
        raise ValueError(f"{predicted[known].isna().sum()} hours have no forecast")

    error = (predicted[known] - actual[known]).abs()
    return Scores(
        mae=float(error.mean()),
        rmse=float(np.sqrt((error**2).mean())),
        mape=float((error / actual[known]).mean()),
        p90=float(error.quantile(0.9)),
        hours=int(known.sum()),
        days=int(day[known].nunique()),
    )


@dataclass(frozen=True)
class Difference:
    """How much larger the error of the second forecast is, with the range that luck allows."""

    mean: float
    low: float
    high: float

    @property
    def is_tie(self) -> bool:
        """Zero is inside the range, so the difference can be luck."""
        return self.low <= 0 <= self.high


def compare_errors(
    first: pd.Series, second: pd.Series, day: pd.Series, draws: int = 5_000
) -> Difference:
    """Compare two errors on the same hours. The range holds 95% of the results that other days
    like these would give.

    We draw whole days again and again, because the hours of one day are not independent. Days
    next to each other are alike as well, so the real range is a little wider.
    """
    by_day = (second - first).dropna().groupby(day).agg(["sum", "size"]).to_numpy(dtype=float)
    chosen = np.random.default_rng(0).integers(len(by_day), size=(draws, len(by_day)))
    totals = by_day[chosen].sum(axis=1)
    low, high = np.quantile(totals[:, 0] / totals[:, 1], [0.025, 0.975])
    return Difference(by_day[:, 0].sum() / by_day[:, 1].sum(), float(low), float(high))


def find_slices(
    features: pd.DataFrame, day: pd.Series, peak_hours: tuple[int, ...], extreme_share: float
) -> dict[str, pd.Series]:
    """Mark the hours that belong to each group we want to check on its own."""
    temperature = features.groupby(day)["temperature_c"].mean()
    count = max(1, round(len(temperature) * extreme_share))
    return {
        "all": pd.Series(True, index=features.index),
        "peak hours": features["hour"].isin(peak_hours),
        "weekend": features["day_of_week"] >= 5,
        "holiday": features["is_holiday"] == 1,
        "hottest days": day.isin(temperature.nlargest(count).index),
        "coldest days": day.isin(temperature.nsmallest(count).index),
    }

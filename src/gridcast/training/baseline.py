"""The simple forecast that every model has to beat."""

from typing import Self

import pandas as pd

HOURS_PER_WEEK = 168


class SeasonalNaive:
    """Tomorrow looks like the same hour in the newest week that is known.

    That is last week in New York, and two weeks ago in Zurich. When the hour is missing, use the
    week before.
    """

    def fit(self, features: pd.DataFrame, target: pd.Series) -> Self:
        """Nothing to learn. It is here so that all models are used in the same way."""
        return self

    def predict(self, features: pd.DataFrame) -> pd.Series:
        lags = [
            int(name.removeprefix("demand_lag_").removesuffix("h"))
            for name in features
            if name.startswith("demand_lag_")
        ]
        weeks = sorted(lag for lag in lags if lag % HOURS_PER_WEEK == 0)
        if not weeks:
            raise ValueError("the simple forecast needs demand from one or more whole weeks ago")
        forecast = features[f"demand_lag_{weeks[0]}h"]
        for lag in weeks[1:]:
            forecast = forecast.fillna(features[f"demand_lag_{lag}h"])
        return forecast

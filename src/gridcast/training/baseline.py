"""The simple forecast that every model has to beat."""

from typing import Self

import pandas as pd


class SeasonalNaive:
    """Tomorrow looks like the same hour last week.

    When that hour is missing, use the week before.
    """

    def fit(self, features: pd.DataFrame, target: pd.Series) -> Self:
        """Nothing to learn. It is here so that all models are used in the same way."""
        return self

    def predict(self, features: pd.DataFrame) -> pd.Series:
        return features["demand_lag_168h"].fillna(features["demand_lag_336h"])

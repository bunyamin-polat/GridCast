"""A linear model for the general rule, and XGBoost for everything the rule gets wrong."""

from typing import Self

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin, clone
from sklearn.linear_model import Ridge
from xgboost import XGBRegressor

from gridcast.core.features import AVERAGE_TEMPERATURE, TEMPERATURE

USUAL_LEVEL = "demand_mean_168h"
SATURDAY = 5


class TwoStepModel(RegressorMixin, BaseEstimator):
    """XGBoost cannot go beyond what it has seen: at a record 40 °C, it answers as if it were 35 °C.

    The linear step learns how much demand rises per degree, so its forecast keeps rising. XGBoost
    then learns the errors of the linear step, with all inputs.

    MLflow stores the name and place of this class together with the model. After a move or a
    rename, older versions can no longer be loaded.
    """

    def __init__(self, trees: XGBRegressor, heating_below_c: float, cooling_above_c: float) -> None:
        self.trees = trees
        self.heating_below_c = heating_below_c
        self.cooling_above_c = cooling_above_c

    def fit(self, features: pd.DataFrame, target: pd.Series) -> Self:
        """Learn the linear rule first, then its errors."""
        self.usual_level_ = float(features[USUAL_LEVEL].median())
        inputs = self._linear_inputs(features)
        self.linear_ = Ridge(alpha=1.0).fit(inputs, target)
        self.trees_ = clone(self.trees).fit(features, target - self.linear_.predict(inputs))
        self.feature_names_in_ = features.columns.to_numpy(dtype=object)
        return self

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        """Add the linear rule and the correction by the trees."""
        rule = self.linear_.predict(self._linear_inputs(features))
        return rule + self.trees_.predict(features)

    def _linear_inputs(self, features: pd.DataFrame) -> np.ndarray:
        return linear_inputs(
            features, self.heating_below_c, self.cooling_above_c, self.usual_level_
        )


def linear_inputs(
    features: pd.DataFrame, heating_below_c: float, cooling_above_c: float, usual_level: float
) -> np.ndarray:
    """Return a small table of numbers in which demand changes in straight lines."""
    # One column per hour, and one more per hour for the weekend.
    hours = features["hour"].to_numpy()[:, None] == np.arange(24)
    weekend = features["day_of_week"].to_numpy()[:, None] >= SATURDAY
    # The average of all weather points, now and over the last 24 hours.
    now = features.filter(regex=f"^{TEMPERATURE}").mean(axis="columns")
    day = features.filter(regex=f"^{AVERAGE_TEMPERATURE}").mean(axis="columns").fillna(now)
    temperature = np.column_stack([now, day])
    heating = (heating_below_c - temperature).clip(min=0)
    cooling = (temperature - cooling_above_c).clip(min=0)
    # Average demand of the last known week, in thousands so all columns have a similar size.
    level = features[[USUAL_LEVEL]].fillna(usual_level).to_numpy() / 1000
    return np.hstack(
        [
            hours,
            hours * weekend,
            heating,
            cooling,
            weekend * heating,
            weekend * cooling,
            # A hot afternoon needs far more cooling than a hot night.
            hours * cooling[:, [0]],
            hours * cooling[:, [1]],
            level,
            # Other special days are left to XGBoost. With them, the error was higher.
            features[["is_holiday"]],
        ]
    ).astype(float)

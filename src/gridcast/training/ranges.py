"""Learns how far off the forecasts usually are, to give a range and not only one number.

The range should hold the real demand 8 out of 10 times. It is narrow on easy hours, such as mild
nights, and wide on hard ones, such as hot afternoons.
"""

import numpy as np
import pandas as pd
from xgboost import XGBRegressor

from gridcast.training.backtest import TARGET

SHARES = (0.1, 0.9)  # one of ten real values is below the range, and one is above it
COVERAGE = SHARES[1] - SHARES[0]
FORECAST = "forecast_mwh"
INPUTS = [
    "temperature_c",
    "temperature_mean_24h",
    "heating_degrees",
    "cooling_degrees",
    "hour",
    "month",
    "day_of_week",
    "is_holiday",
    FORECAST,
]


def fit_range(dataset: pd.DataFrame, forecast: pd.Series, seed: int) -> XGBRegressor:
    """Learn the usual errors. The forecasts must be for hours their model has not seen.

    The errors on the training data are much too small. Few small trees are enough here, and many
    hours in each leaf keep single bad days from making the range wide.
    """
    hours = dataset.loc[forecast.index]
    known = hours[TARGET].notna()
    error = (hours[TARGET] - forecast)[known]
    model = XGBRegressor(
        objective="reg:quantileerror",
        quantile_alpha=list(SHARES),
        n_estimators=200,
        max_depth=3,
        learning_rate=0.05,
        min_child_weight=100,
        subsample=0.8,
        random_state=seed,
    )
    return model.fit(_inputs(hours, forecast)[known], error)


def predict_range(model: XGBRegressor, features: pd.DataFrame, forecast: pd.Series) -> pd.DataFrame:
    """Return the lowest and the highest likely demand, `low_mwh` and `high_mwh`, for each hour."""
    errors = np.sort(model.predict(_inputs(features, forecast)), axis=1)
    # The forecast itself is always inside.
    low, high = errors[:, 0].clip(max=0), errors[:, 1].clip(min=0)
    return pd.DataFrame({"low_mwh": forecast + low, "high_mwh": forecast + high})


def coverage(actual: pd.Series, limits: pd.DataFrame) -> float:
    """Return the share of hours in which the real demand was inside the range."""
    known = actual.notna()
    inside = actual.between(limits["low_mwh"], limits["high_mwh"])
    return float(inside[known].mean())


def _inputs(features: pd.DataFrame, forecast: pd.Series) -> pd.DataFrame:
    return features.assign(**{FORECAST: forecast})[INPUTS].astype(float)

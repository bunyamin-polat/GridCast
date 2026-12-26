"""Makes the forecast for one day, and always returns one if there is any way to do so."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import pandas as pd

from gridcast.config import Config
from gridcast.core.calendar import forecast_time, hours_in_days
from gridcast.core.demand import fill_missing_hours, hide_unpublished
from gridcast.core.features import TEMPERATURE, build_features
from gridcast.core.quality import DataQualityError
from gridcast.inference.fallback import naive_forecast
from gridcast.training.backtest import Model, select_inputs

logger = logging.getLogger(__name__)

MODEL, FALLBACK = "model", "fallback"
NAIVE = "naive"  # stored in place of a model version


@dataclass(frozen=True)
class DayForecast:
    """The forecast for one local day, and how it was made."""

    issue_time: pd.Timestamp
    values: pd.Series  # MWh, one value per hour of the day, by start of the hour in UTC
    model_version: str
    source: str
    problem: str | None = None  # why the fallback was used
    features: pd.DataFrame | None = None  # what the model saw, one row per hour
    limits: pd.DataFrame | None = None  # the likely range: low_mwh and high_mwh, one row per hour


def forecast_day(
    day: date,
    demand: pd.DataFrame,
    load_weather: Callable[[], pd.DataFrame],
    load_model: Callable[[], tuple[str, Model]],
    config: Config,
) -> DayForecast:
    """Forecast a local day with only what is known at 10:00 the day before.

    Weather and model are passed as functions, so a failure while loading them also ends in the
    fallback.
    """
    issue_time = forecast_time(day, config.timezone)
    hours = hours_in_days(day, day, config.timezone)
    known = hide_unpublished(demand, issue_time, config.demand.published_after_hours)
    try:
        version, model = load_model()
        features = build_inputs(day, demand, load_weather(), config)
        values = model_forecast(model, features, hours, config)
    except Exception as error:  # whatever goes wrong, the planner still needs a forecast
        logger.exception("the model could not make a forecast for %s, using the fallback", day)
        problem = f"{type(error).__name__}: {error}"
        simple = naive_forecast(known, hours, config.features.safe_lag_hours)
        return DayForecast(issue_time, simple, NAIVE, FALLBACK, problem)
    return DayForecast(issue_time, values, version, MODEL, features=features)


def build_inputs(
    day: date, demand: pd.DataFrame, weather: pd.DataFrame, config: Config
) -> pd.DataFrame:
    """Return the features for a local day, with only what is known at 10:00 the day before."""
    hours = hours_in_days(day, day, config.timezone)
    made_at = forecast_time(day, config.timezone)
    demand = hide_unpublished(demand, made_at, config.demand.published_after_hours)
    # The features stop at the newest hour that is always known. Later hours may be empty.
    newest = hours[-1] - pd.Timedelta(hours=config.features.safe_lag_hours)
    needed = demand[demand["time"] <= newest]
    missing = int(needed["demand_mwh"].isna().sum())
    if missing > 0:
        logger.warning("%d hours of recent demand are missing, using earlier days", missing)
    demand = fill_missing_hours(
        needed, config.forecast.max_missing_hours, config.forecast.fill_from_days_back
    )
    features = build_features(demand, weather, hours, config.timezone, config.features)
    if features.filter(like=TEMPERATURE).isna().any(axis=None):
        raise DataQualityError("the weather forecast is incomplete")
    return features


def model_forecast(
    model: Model, features: pd.DataFrame, hours: pd.DatetimeIndex, config: Config
) -> pd.Series:
    """Return the forecast of a model, or fail when it is impossible."""
    values = pd.Series(model.predict(select_inputs(model, features)), index=hours, dtype=float)

    limits = config.demand.plausible_mwh
    if not values.between(limits.min, limits.max).all():
        raise DataQualityError(f"impossible forecast between {values.min()} and {values.max()} MWh")
    return values

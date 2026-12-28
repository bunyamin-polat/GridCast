"""Makes and stores forecasts, and compares them with what really happened."""

import logging
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from functools import cache
from math import ceil

import pandas as pd
from xgboost import XGBRegressor

from gridcast.adapters.forecast_store import ForecastStore, open_store
from gridcast.adapters.registry import CHAMPION, SHADOW, WEATHER_TAG, RegisteredModel, Registry
from gridcast.config import Config
from gridcast.core.calendar import forecast_time, hours_in_days
from gridcast.core.demand import newest_known_hour
from gridcast.core.drift import find_unseen_values
from gridcast.inference.batch import (
    MODEL,
    NAIVE,
    DayForecast,
    build_inputs,
    forecast_day,
    model_forecast,
)
from gridcast.inference.fallback import naive_forecast
from gridcast.jobs.sources import load_recent_demand, load_recent_weather, open_client
from gridcast.training.backtest import select_inputs
from gridcast.training.dataset import load_dataset
from gridcast.training.ranges import predict_range

logger = logging.getLogger(__name__)

# Real demand of the newest days is read again every time, because it can still be corrected.
DAYS_TO_REPEAT = 14
# Demand that has not arrived after this many days will never come. We stop asking for it.
DAYS_TO_WAIT = 60


def run_forecast(config: Config) -> None:
    """Forecast tomorrow and store the result."""
    day = today(config) + timedelta(days=1)

    @cache
    def champion() -> RegisteredModel:
        return load_champion(config)

    with open_client() as client:
        demand, _ = load_recent_demand(client, config, history_start(config, day), day)
        forecast = forecast_day(
            day,
            demand,
            load_weather=lambda: load_recent_weather(
                client, config_for(champion(), config), day, day
            ),
            load_model=lambda: _version_and_model(champion()),
            config=config,
        )
    [forecast] = add_ranges(config, [forecast])
    store_forecasts(config, [forecast])
    record_newest_demand(config, demand)
    if forecast.features is not None:
        check_for_unseen_inputs(champion(), config, day, forecast.features)
        forecast_in_background(config_for(champion(), config), day, demand, forecast)

    local = forecast.values.tz_convert(config.timezone)
    logger.info(
        "%s, forecast for %s from %s %s: %.0f to %.0f MWh, highest at %s",
        config.region.name,
        day,
        forecast.source,
        forecast.model_version,
        local.min(),
        local.max(),
        f"{local.idxmax():%H:%M}",
    )


def forecast_if_missing(config: Config) -> None:
    """Forecast tomorrow when the normal job did not, because the computer was off at 10:00.

    A forecast at 16:00 is as fair as one at 10:00: it only uses what was known at 10:00.
    """
    tomorrow = today(config) + timedelta(days=1)
    planned = forecast_time(tomorrow, config.timezone)
    if now(config) < planned:
        return  # the normal job still comes
    with open_store(config.region.key, **config.database.model_dump()) as store:
        if planned in store.read_issued_in_time():
            return
    logger.warning("there is no forecast for tomorrow yet, making it now")
    run_forecast(config)


def add_ranges(config: Config, forecasts: list[DayForecast]) -> list[DayForecast]:
    """Add the range that holds the real demand 8 out of 10 times.

    A forecast without a range is still useful, so nothing that goes wrong here may stop it.
    """
    versions = {forecast.model_version for forecast in forecasts if forecast.source == MODEL}
    try:
        registry = Registry(config.registry)
        models = {
            version: registry.load_range(version, config.saved_models) for version in versions
        }
        return [_add_range(models.get(one.model_version), one) for one in forecasts]
    except Exception:
        logger.exception("could not calculate the range, the forecast is not affected")
        return forecasts


def _add_range(model: XGBRegressor | None, forecast: DayForecast) -> DayForecast:
    if model is None or forecast.features is None:
        return forecast
    features = forecast.features.set_index("time")
    return replace(forecast, limits=predict_range(model, features, forecast.values))


def record_newest_demand(config: Config, demand: pd.DataFrame) -> None:
    """Store which demand was the newest just now, to learn how late the source really is."""
    newest = newest_known_hour(demand)
    if newest is None:
        logger.warning("there is no recent demand at all")
        return
    with open_store(config.region.key, **config.database.model_dump()) as store:
        store.save_arrival(newest.to_pydatetime(), datetime.now(UTC))
    logger.info("newest demand: %s", f"{newest.tz_convert(config.timezone):%d %B %H:%M}")


def forecast_in_background(
    config: Config, day: date, demand: pd.DataFrame, real: DayForecast
) -> None:
    """Let the shadow model forecast the same day, if there is one.

    `config` has the weather of the model in use. A shadow that was trained with the other weather
    gets its own. The real forecast is already stored. Whatever goes wrong here must not change
    that.
    """
    try:
        registry = Registry(config.registry)
        if registry.find(SHADOW) is None:
            return
        shadow = registry.load(SHADOW)
        own, features = config_for(shadow, config), real.features
        if own.weather != config.weather:
            with open_client() as client:
                features = build_inputs(
                    day, demand, load_recent_weather(client, own, day, day), own
                )
        values = model_forecast(shadow.model, features, real.values.index, config)
        with open_store(config.region.key, **config.database.model_dump()) as store:
            store.save_shadow(values, real.issue_time.to_pydatetime(), shadow.version)
    except Exception:
        logger.exception("the model in the background failed, the real forecast is not affected")
        return
    difference = (values - real.values).abs().mean()
    logger.info(
        "version %s forecast in the background, %.0f MWh away from the real forecast on average",
        shadow.version,
        difference,
    )


def report_shadow(store: ForecastStore) -> None:
    """Log how the model in the background does, compared with the model in use."""
    result = store.read_shadow_result()
    if result is not None:
        logger.info(
            "in the background: version %s has an error of %.1f, the model in use %.1f. Better on"
            " %d of %d days",
            result["shadow_version"],
            result["shadow_error"],
            result["model_error"],
            result["better"],
            result["days"],
        )


def check_for_unseen_inputs(
    champion: RegisteredModel, config: Config, day: date, features: pd.DataFrame
) -> None:
    """Warn when the model has to forecast something it has never seen, such as record heat.

    `features` can have more columns than the model in use needs. Those are not checked.
    """
    try:
        training = load_dataset(
            config_for(champion, config), config.split.train.start, config.split.test.end
        )
    except FileNotFoundError:
        logger.info("no training data on this computer, so unusual inputs are not checked")
        return
    unseen = find_unseen_values(training, select_inputs(champion.model, features))
    for row in unseen.itertuples():
        logger.warning(
            "%s is %.1f for %s, the model has only seen values up to %.1f (%d hours)",
            row.feature,
            row.value,
            day,
            row.limit_seen,
            row.hours,
        )
    with open_store(config.region.key, **config.database.model_dump()) as store:
        store.save_unseen(day, unseen)


def run_backfill(config: Config) -> None:
    """Forecast past days as if it were that morning, and store the results.

    It starts with the first day the model in use has not seen, and ends today. Days that have a
    real forecast are left out: what we said in time never changes.
    """
    champion = load_champion(config)
    first, last = first_fair_day(champion, config.features.safe_lag_hours), today(config)
    with open_store(config.region.key, **config.database.model_dump()) as store:
        in_time = store.read_issued_in_time()
    days = [
        day.date()
        for day in pd.date_range(first, last)
        if forecast_time(day.date(), config.timezone) not in in_time
    ]
    if not days:
        logger.info("model version %s has no past days to forecast", champion.version)
        return
    with open_client() as client:
        demand, _ = load_recent_demand(client, config, history_start(config, days[0]), days[-1])
        weather = load_recent_weather(client, config_for(champion, config), days[0], days[-1])

    forecasts = [
        forecast_day(
            day,
            _recent(demand, day, config),
            load_weather=lambda: weather,
            load_model=lambda: _version_and_model(champion),
            config=config,
        )
        for day in days
    ]
    store_forecasts(config, add_ranges(config, forecasts))
    fallbacks = sum(forecast.source == "fallback" for forecast in forecasts)
    logger.info(
        "stored %d days from %s to %s, %d fallbacks", len(days), days[0], days[-1], fallbacks
    )


def run_comparison(config: Config) -> None:
    """Store what really happened next to our forecasts.

    It covers every forecast that still waits for real demand, whichever model made it. The newest
    days are always read again, because the sources correct their values.
    """
    forecasts = read_forecasts_to_compare(config)
    if forecasts.empty:
        logger.info("there are no forecasts to compare")
        return
    hours = pd.DatetimeIndex(forecasts["time"])
    first, last = (hour.tz_convert(config.timezone).date() for hour in (hours[0], hours[-1]))
    with open_client() as client:
        demand, operator = load_recent_demand(client, config, history_start(config, first), last)
    record_newest_demand(config, demand)

    table = pd.DataFrame(
        {
            "demand_mwh": demand.set_index("time")["demand_mwh"].reindex(hours),
            "naive_mwh": naive_forecast(demand, hours, config.features.safe_lag_hours),
            "expected_error": expected_errors_by_version(forecasts, config),
        }
    )
    if operator is not None:
        table["operator_mwh"] = operator.set_index("time")["operator_mwh"].reindex(hours)

    with open_store(config.region.key, **config.database.model_dump()) as store:
        # The dashboard reads these tables.
        normal_delay = config.features.safe_lag_hours // 24 - 1
        store.save_region(config.region.name, config.timezone.key, normal_delay)
        store.save_actuals(table)
        report_shadow(store)
        recent = store.read_recent_errors(first, DAYS_TO_REPEAT)
        inside = store.read_share_in_range(hours[0].to_pydatetime())
    if recent["days"]:
        logger.info(
            "average error of the last %d known days: %.1f MWh, simple forecast %.1f MWh",
            recent["days"],
            recent["model_error"],
            recent["naive_error"],
        )
        logger.info(
            "on average, these forecasts were %.1f MWh too %s",
            abs(recent["model_bias"]),
            "high" if recent["model_bias"] > 0 else "low",
        )
    if inside is not None:
        logger.info("%.0f%% of them were inside the range, 80%% are wanted", inside * 100)


def read_forecasts_to_compare(config: Config) -> pd.DataFrame:
    """Return the stored forecasts that wait for real demand, and all of the newest days."""
    last = today(config)
    first = last - timedelta(days=DAYS_TO_REPEAT)
    with open_store(config.region.key, **config.database.model_dump()) as store:
        waiting = store.read_first_waiting()
        if waiting is not None:
            oldest = max(
                waiting.astimezone(config.timezone).date(), last - timedelta(days=DAYS_TO_WAIT)
            )
            first = min(first, oldest)
        hours = hours_in_days(first, last, config.timezone)
        return store.read(hours[0], hours[-1] + pd.Timedelta(hours=1))


def expected_errors_by_version(forecasts: pd.DataFrame, config: Config) -> pd.Series:
    """Return for each hour the error that is normal for the model behind its forecast.

    It is empty when nobody knows it: MLflow is down, or the region has no model yet. The real
    errors are stored anyway, and the next comparison adds what is missing.
    """
    registry = Registry(config.registry)
    result = pd.Series(float("nan"), index=pd.DatetimeIndex(forecasts["time"]))
    try:
        for version, rows in forecasts.groupby("model_version"):
            # Behind a fallback stands the model that should have made the forecast.
            known = registry.find(CHAMPION) if version == NAIVE else version
            if known is None:
                continue
            hours = pd.DatetimeIndex(rows["time"])
            local = hours.tz_convert(config.timezone)
            result[hours] = expected_errors(local, registry.metrics(known))
    except Exception:
        logger.exception("could not read the normal errors, the real errors are not affected")
    return result


def now(config: Config) -> datetime:
    """Return the current time in the region."""
    return datetime.now(config.timezone)


def today(config: Config) -> date:
    """Return the current day in the region."""
    return now(config).date()


def history_start(config: Config, day: date) -> date:
    """Return the first day of demand that the forecast for `day` needs."""
    return day - timedelta(days=config.forecast.history_days)


def first_fair_day(champion: RegisteredModel, safe_lag_hours: int) -> date:
    """Return the first day whose forecast could be made with this model.

    The training data must be published before the forecast is made. In New York the forecast for
    2 December can use a model trained until 30 November. In Zurich that takes six days longer.
    """
    days = timedelta(days=ceil(safe_lag_hours / 24))
    return date.fromisoformat(champion.tags["trained_until"]) + days


def expected_errors(local_time: pd.DatetimeIndex, reference: Mapping[str, float]) -> list[float]:
    """Return for each hour the error that is normal for this model in the same month.

    It comes from the validation period, or from the test for a model that had its own. A month
    that is not in there gets the average of the months around it.
    """
    period = "validation" if "validation_mae_all" in reference else "test"
    overall = reference[f"{period}_mae_all"]
    known = {month: reference.get(f"{period}_mae_month_{month:02d}") for month in range(1, 13)}

    def expected(month: int) -> float:
        if known[month] is not None:
            return known[month]
        around = [known[(month - 2) % 12 + 1], known[month % 12 + 1]]
        return sum(around) / 2 if None not in around else overall

    by_month = {month: expected(month) for month in set(local_time.month)}
    return [by_month[month] for month in local_time.month]


def config_for(model: RegisteredModel, config: Config) -> Config:
    """Return the settings with the weather forecasts that this model was trained with.

    Models from before there was a choice have no tag. They only know the older forecasts.
    """
    return config.with_weather(model.tags.get(WEATHER_TAG, "two_days_before"))


def load_champion(config: Config) -> RegisteredModel:
    """Load the model in use."""
    return Registry(config.registry).load_champion(config.saved_models)


def store_forecasts(config: Config, forecasts: Iterable[DayForecast]) -> None:
    """Save forecasts together with what the model saw."""
    with open_store(config.region.key, **config.database.model_dump()) as store:
        for forecast in forecasts:
            store.save(
                forecast.values,
                forecast.issue_time.to_pydatetime(),
                forecast.model_version,
                forecast.source,
                forecast.problem,
                forecast.limits,
            )
            if forecast.features is not None:
                store.save_inputs(forecast.features, forecast.issue_time.to_pydatetime())


def _version_and_model(registered: RegisteredModel) -> tuple[str, object]:
    return registered.version, registered.model


def _recent(demand: pd.DataFrame, day: date, config: Config) -> pd.DataFrame:
    """Keep the same number of days the daily run would load."""
    hours = hours_in_days(history_start(config, day), day, config.timezone)
    return demand[demand["time"].isin(hours)]

"""Makes and stores forecasts, and compares them with what really happened."""

import logging
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime, timedelta
from math import ceil

import pandas as pd

from gridcast.adapters.forecast_store import ForecastStore, open_store
from gridcast.adapters.registry import SHADOW, RegisteredModel, Registry
from gridcast.config import Config
from gridcast.core.calendar import hours_in_days
from gridcast.core.demand import newest_known_hour
from gridcast.core.drift import find_unseen_values
from gridcast.inference.batch import DayForecast, forecast_day, model_forecast
from gridcast.inference.fallback import naive_forecast
from gridcast.jobs.sources import load_recent_demand, load_recent_weather, open_client
from gridcast.monitoring.performance import compare_forecasts
from gridcast.training.backtest import select_inputs
from gridcast.training.dataset import load_dataset

logger = logging.getLogger(__name__)


def run_forecast(config: Config) -> None:
    """Forecast tomorrow and store the result."""
    day = today(config) + timedelta(days=1)
    with open_client() as client:
        demand, _ = load_recent_demand(client, config, history_start(config, day), day)
        forecast = forecast_day(
            day,
            demand,
            load_weather=lambda: load_recent_weather(client, config, day, day),
            load_model=lambda: _version_and_model(load_champion(config)),
            config=config,
        )
    store_forecasts(config, [forecast])
    record_newest_demand(config, demand)
    if forecast.features is not None:
        check_for_unseen_inputs(config, day, forecast.features)
        forecast_in_background(config, forecast)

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


def record_newest_demand(config: Config, demand: pd.DataFrame) -> None:
    """Store which demand was the newest just now, to learn how late the source really is."""
    newest = newest_known_hour(demand)
    if newest is None:
        logger.warning("there is no recent demand at all")
        return
    with open_store(config.region.key, **config.database.model_dump()) as store:
        store.save_arrival(newest.to_pydatetime(), datetime.now(UTC))
    logger.info("newest demand: %s", f"{newest.tz_convert(config.timezone):%d %B %H:%M}")


def forecast_in_background(config: Config, real: DayForecast) -> None:
    """Let the shadow model forecast the same day with the same inputs, if there is one.

    The real forecast is already stored. Whatever goes wrong here must not change that.
    """
    try:
        registry = Registry(config.registry)
        if registry.find(SHADOW) is None:
            return
        shadow = registry.load(SHADOW)
        values = model_forecast(shadow.model, real.features, real.values.index, config)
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


def check_for_unseen_inputs(config: Config, day: date, features: pd.DataFrame) -> None:
    """Warn when the model has to forecast something it has never seen, such as record heat.

    `features` can have more columns than the model in use needs. Those are not checked.
    """
    try:
        training = load_dataset(config, config.split.train.start, config.split.test.end)
    except FileNotFoundError:
        logger.info("no training data on this computer, so unusual inputs are not checked")
        return
    model = load_champion(config).model
    unseen = find_unseen_values(training, select_inputs(model, features))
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
    """Forecast every past day as if it were that morning, and store the results.

    It starts with the first day the model in use has not seen, and ends today.
    """
    champion = load_champion(config)
    first, last = first_fair_day(champion, config.features.safe_lag_hours), today(config)
    if first > last:
        logger.info("model version %s has no past days to forecast yet", champion.version)
        return
    with open_client() as client:
        demand, _ = load_recent_demand(client, config, history_start(config, first), last)
        weather = load_recent_weather(client, config, first, last)

    days = [day.date() for day in pd.date_range(first, last)]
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
    store_forecasts(config, forecasts)
    fallbacks = sum(forecast.source == "fallback" for forecast in forecasts)
    logger.info("stored %d days from %s to %s, %d fallbacks", len(days), first, last, fallbacks)


def run_comparison(config: Config) -> None:
    """Compare the stored forecasts of the model in use with actual demand."""
    champion = load_champion(config)
    first, last = first_fair_day(champion, config.features.safe_lag_hours), today(config)
    if first > last:
        logger.info("there is nothing to compare yet")
        return
    hours = hours_in_days(first, last, config.timezone)
    with open_client() as client:
        demand, operator = load_recent_demand(client, config, history_start(config, first), last)
    record_newest_demand(config, demand)
    actual = demand.set_index("time")["demand_mwh"].reindex(hours)
    others = {"naive": naive_forecast(demand, hours, config.features.safe_lag_hours)}
    if operator is not None:
        others["operator"] = operator.set_index("time")["operator_mwh"].reindex(hours)

    with open_store(config.region.key, **config.database.model_dump()) as store:
        # The dashboard reads these tables.
        normal_delay = config.features.safe_lag_hours // 24 - 1
        store.save_region(config.region.name, config.timezone.key, normal_delay)
        reference = Registry(config.registry).metrics(champion.version)
        table = (
            pd.DataFrame(others)
            .add_suffix("_mwh")
            .assign(
                demand_mwh=actual,
                expected_error=expected_errors(hours.tz_convert(config.timezone), reference),
            )
        )
        store.save_actuals(table)
        report_shadow(store)
        stored = store.read(hours[0].to_pydatetime(), hours[-1].to_pydatetime())

    forecasts = {"stored": stored.set_index("time")["forecast_mwh"], **others}
    result = compare_forecasts(actual, forecasts, config.timezone)
    config.reports.mkdir(parents=True, exist_ok=True)
    result.to_csv(config.reports / "comparison.csv", index=False)
    logger.info("average error (MWh)\n%s", result.round(1).to_string(index=False))


def today(config: Config) -> date:
    return datetime.now(config.timezone).date()


def history_start(config: Config, day: date) -> date:
    return day - timedelta(days=config.forecast.history_days)


def first_fair_day(champion: RegisteredModel, safe_lag_hours: int) -> date:
    """Return the first day whose forecast could be made with this model.

    The training data must be published before the forecast is made. In New York the forecast for
    2 December can use a model trained until 30 November. In Zurich that takes six days longer.
    """
    days = timedelta(days=ceil(safe_lag_hours / 24))
    return date.fromisoformat(champion.tags["trained_until"]) + days


def expected_errors(local_time: pd.DatetimeIndex, reference: Mapping[str, float]) -> list[float]:
    """Return for each hour the error the model had in its test in the same month.

    A month that was not in the test gets the average of the months around it.
    """
    overall = reference["test_mae_all"]
    known = {month: reference.get(f"test_mae_month_{month:02d}") for month in range(1, 13)}

    def expected(month: int) -> float:
        if known[month] is not None:
            return known[month]
        around = [known[(month - 2) % 12 + 1], known[month % 12 + 1]]
        return sum(around) / 2 if None not in around else overall

    by_month = {month: expected(month) for month in set(local_time.month)}
    return [by_month[month] for month in local_time.month]


def load_champion(config: Config) -> RegisteredModel:
    return Registry(config.registry).load_champion(config.saved_models)


def store_forecasts(config: Config, forecasts: Iterable[DayForecast]) -> None:
    with open_store(config.region.key, **config.database.model_dump()) as store:
        for forecast in forecasts:
            store.save(
                forecast.values,
                forecast.issue_time.to_pydatetime(),
                forecast.model_version,
                forecast.source,
                forecast.problem,
            )
            if forecast.features is not None:
                store.save_inputs(forecast.features, forecast.issue_time.to_pydatetime())


def _version_and_model(registered: RegisteredModel) -> tuple[str, object]:
    return registered.version, registered.model


def _recent(demand: pd.DataFrame, day: date, config: Config) -> pd.DataFrame:
    """Keep the same number of days the daily run would load."""
    hours = hours_in_days(history_start(config, day), day, config.timezone)
    return demand[demand["time"].isin(hours)]

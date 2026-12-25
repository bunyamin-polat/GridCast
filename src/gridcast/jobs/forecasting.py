"""Makes and stores forecasts."""

import logging
from datetime import datetime, timedelta

from gridcast.adapters.eia import download_demand, read_demand
from gridcast.adapters.forecast_store import ForecastStore
from gridcast.adapters.registry import Registry
from gridcast.config import Config
from gridcast.core.calendar import hours_in_days
from gridcast.core.demand import clean_recent_demand
from gridcast.inference.batch import forecast_day
from gridcast.jobs.sources import load_recent_weather, open_client

logger = logging.getLogger(__name__)


def run_forecast(config: Config) -> None:
    """Forecast tomorrow and store the result."""
    day = datetime.now(config.timezone).date() + timedelta(days=1)
    first = day - timedelta(days=config.forecast.history_days)
    registry = Registry(config.registry)

    with open_client() as client:
        paths = download_demand(client, config.paths.raw / "eia", first, day)
        demand = clean_recent_demand(
            read_demand(paths, config.demand.region),
            hours_in_days(first, day, config.timezone),
            config.demand.plausible_mwh.min,
            config.demand.plausible_mwh.max,
        )
        forecast = forecast_day(
            day,
            demand,
            load_weather=lambda: load_recent_weather(client, config, day),
            load_model=lambda: registry.load_champion(config.paths.models),
            config=config,
        )

    database = config.database
    with ForecastStore(database.host, database.port, database.name) as store:
        store.save(
            forecast.values,
            forecast.issue_time.to_pydatetime(),
            forecast.model_version,
            forecast.source,
        )
    local = forecast.values.tz_convert(config.timezone)
    logger.info(
        "forecast for %s from %s %s: %.0f to %.0f MWh, highest at %s",
        day,
        forecast.source,
        forecast.model_version,
        local.min(),
        local.max(),
        f"{local.idxmax():%H:%M}",
    )

"""Starts the API with the real database and model: `make api`."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import FastAPI
from psycopg_pool import ConnectionPool

from gridcast.adapters.forecast_store import ForecastStore, connection_settings
from gridcast.adapters.registry import Registry
from gridcast.config import Config, load_all_configs
from gridcast.serving.app import RegionService, create_app
from gridcast.serving.current_model import CurrentModel


def build() -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    configs = load_all_configs()
    # Database and serving settings are the same for all regions.
    shared = next(iter(configs.values()))
    settings = shared.serving
    pool = ConnectionPool(
        kwargs=connection_settings(**shared.database.model_dump()),
        min_size=settings.min_connections,
        max_size=settings.max_connections,
        timeout=settings.wait_seconds,
        # Replaces connections that broke, for example after a database restart.
        check=ConnectionPool.check_connection,
        open=False,
    )

    @contextmanager
    def open_store(region: str) -> Iterator[ForecastStore]:
        with pool.connection() as connection:
            yield ForecastStore(connection, region)

    return create_app(
        {key: _make_service(config) for key, config in configs.items()},
        open_store,
        settings.keep_answers_seconds,
        start=pool.open,
        stop=pool.close,
    )


def _make_service(config: Config) -> RegionService:
    registry = Registry(config.registry)
    model = CurrentModel(
        lambda: registry.load_champion(config.saved_models), config.serving.model_refresh_seconds
    )
    return RegionService(config, model)

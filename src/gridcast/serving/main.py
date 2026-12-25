"""Starts the API with the real database and model: `make api`."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import FastAPI
from psycopg_pool import ConnectionPool

from gridcast.adapters.forecast_store import ForecastStore, connection_settings
from gridcast.adapters.registry import Registry
from gridcast.config import config_path, load_config
from gridcast.serving.app import create_app
from gridcast.serving.current_model import CurrentModel


def build() -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    config = load_config(config_path())
    settings = config.serving
    pool = ConnectionPool(
        kwargs=connection_settings(**config.database.model_dump()),
        min_size=settings.min_connections,
        max_size=settings.max_connections,
        timeout=settings.wait_seconds,
        # Replaces connections that broke, for example after a database restart.
        check=ConnectionPool.check_connection,
        open=False,
    )

    @contextmanager
    def open_store() -> Iterator[ForecastStore]:
        with pool.connection() as connection:
            yield ForecastStore(connection)

    registry = Registry(config.registry)
    model = CurrentModel(
        lambda: registry.load_champion(config.paths.models), settings.model_refresh_seconds
    )
    return create_app(config, open_store, model, start=pool.open, stop=pool.close)

"""Starts the API with the real database and model: `make api`."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fastapi import FastAPI
from psycopg_pool import ConnectionPool

from gridcast.adapters.forecast_store import ForecastStore, connection_settings
from gridcast.adapters.registry import Registry
from gridcast.config import Config, load_all_configs
from gridcast.logs import configure_logging
from gridcast.serving.app import RegionService, create_app
from gridcast.serving.current_model import CurrentModel

WEB_PAGE = Path("web/dist")


def build() -> FastAPI:
    """Connect the API to Postgres and MLflow."""
    configure_logging()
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
        # Built by `make web`. Without it, there is only the API.
        web_page=WEB_PAGE if WEB_PAGE.is_dir() else None,
        start=pool.open,
        stop=pool.close,
    )


def _make_service(config: Config) -> RegionService:
    registry = Registry(config.registry)
    model = CurrentModel(
        lambda: registry.load_champion(config.saved_models), config.serving.model_refresh_seconds
    )
    return RegionService(config, model)

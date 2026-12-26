"""Gives each test process its own schema in the real Postgres, with the real tables and views."""

import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest

from gridcast.adapters.forecast_store import open_store

ROOT = Path(__file__).parents[2]
# One name per process, so parts of the tests can run at the same time.
SCHEMA = f"gridcast_test_{os.getpid()}"
TABLES = (
    "forecasts, forecast_inputs, regions, actuals, unseen_inputs, demand_arrivals, shadow_forecasts"
)


def run_sql(statement: str) -> None:
    with psycopg.connect(
        host="localhost",
        port=5434,
        dbname="gridcast",
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    ) as connection:
        connection.execute(statement)


@pytest.fixture(scope="session")
def _tables_and_views(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """The program makes the tables and dbt makes the views, like `make views`."""
    run_sql(f"CREATE SCHEMA {SCHEMA}")
    os.environ["PGOPTIONS"] = f"-c search_path={SCHEMA}"
    try:
        with open_store("new_york", "localhost", 5434, "gridcast") as store:
            store.create_tables()
        folder = tmp_path_factory.mktemp("dbt")
        command = ["dbt", "run", "--quiet", "--project-dir", "dbt", "--profiles-dir", "dbt"]
        command += ["--target-path", str(folder), "--log-path", str(folder)]
        environment = {**os.environ, "POSTGRES_SCHEMA": SCHEMA}
        subprocess.run(command, cwd=ROOT, env=environment, check=True)
        yield
    finally:
        del os.environ["PGOPTIONS"]
        run_sql(f"DROP SCHEMA {SCHEMA} CASCADE")


@pytest.fixture
def _schema(_tables_and_views: None) -> None:
    """Every test starts with empty tables."""
    run_sql(f"SET search_path TO {SCHEMA}; TRUNCATE {TABLES}")

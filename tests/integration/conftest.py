"""Gives each test its own empty schema in the real Postgres."""

import os
from collections.abc import Iterator

import psycopg
import pytest

# One name per process, so parts of the tests can run at the same time.
SCHEMA = f"gridcast_test_{os.getpid()}"


def run_sql(statement: str) -> None:
    with psycopg.connect(
        host="localhost",
        port=5434,
        dbname="gridcast",
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    ) as connection:
        connection.execute(statement)


@pytest.fixture
def _schema(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    run_sql(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
    run_sql(f"CREATE SCHEMA {SCHEMA}")
    monkeypatch.setenv("PGOPTIONS", f"-c search_path={SCHEMA}")
    yield
    monkeypatch.delenv("PGOPTIONS")
    run_sql(f"DROP SCHEMA {SCHEMA} CASCADE")

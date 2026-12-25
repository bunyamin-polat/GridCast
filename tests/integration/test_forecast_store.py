"""These tests use a real Postgres, in a separate schema that is removed afterwards."""

import os
from collections.abc import Iterator
from contextlib import AbstractContextManager

import pandas as pd
import psycopg
import pytest

from gridcast.adapters.forecast_store import ForecastStore
from gridcast.adapters.forecast_store import open_store as connect

HOURS = pd.date_range("2026-01-01 05:00", periods=3, freq="h", tz="UTC", unit="us")
ISSUE = pd.Timestamp("2025-12-31 15:00", tz="UTC").to_pydatetime()
SCHEMA = "gridcast_test"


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


def open_store() -> AbstractContextManager[ForecastStore]:
    return connect("localhost", 5434, "gridcast")


def values(first: float) -> pd.Series:
    return pd.Series([first, first + 1, first + 2], index=HOURS)


@pytest.mark.usefixtures("_schema")
def test_running_twice_replaces_the_rows() -> None:
    for first in (100.0, 200.0):
        with open_store() as store:
            store.save(values(first), ISSUE, "1", "model")

    with open_store() as store:
        saved = store.read(HOURS[0], HOURS[-1])

    assert saved["forecast_mwh"].tolist() == [200.0, 201.0]  # the end is not included
    assert saved["time"].tolist() == list(HOURS[:2])


@pytest.mark.usefixtures("_schema")
def test_model_forecast_wins_over_a_later_fallback() -> None:
    with open_store() as store:
        store.save(values(100.0), ISSUE, "1", "model")
    with open_store() as store:
        store.save(values(500.0), ISSUE, "naive", "fallback")
        saved = store.read(HOURS[0], HOURS[-1])

    assert saved["source"].unique().tolist() == ["model"]


@pytest.mark.usefixtures("_schema")
def test_a_bad_value_saves_nothing() -> None:
    with pytest.raises(psycopg.errors.CheckViolation), open_store() as store:
        store.save(values(100.0), ISSUE, "1", "model")
        store.save(values(-1.0), ISSUE, "2", "model")

    with open_store() as store:
        assert store.read(HOURS[0], HOURS[-1]).empty


@pytest.mark.usefixtures("_schema")
def test_inputs_come_back_as_they_were_saved() -> None:
    features = pd.DataFrame({"time": HOURS, "hour": [0, 1, 2], "demand_lag_48h": [1.5, None, 3.5]})
    with open_store() as store:
        store.save_inputs(features, ISSUE)
        store.save_inputs(features, ISSUE)
        saved = store.read_inputs(HOURS[0], HOURS[-1] + pd.Timedelta(hours=1))

    assert saved["hour"].tolist() == [0, 1, 2]
    assert saved["demand_lag_48h"].isna().tolist() == [False, True, False]

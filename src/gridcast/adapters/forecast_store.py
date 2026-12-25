"""Stores forecasts in Postgres."""

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

import pandas as pd
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

CREATE_TABLES = """
CREATE TABLE IF NOT EXISTS forecasts (
    target_time   timestamptz      NOT NULL,  -- start of the hour the forecast is for
    issue_time    timestamptz      NOT NULL,  -- when the forecast is made: 10:00 the day before
    model_version text             NOT NULL,
    source        text             NOT NULL CHECK (source IN ('model', 'fallback')),
    forecast_mwh  double precision NOT NULL CHECK (forecast_mwh > 0),
    saved_at      timestamptz      NOT NULL DEFAULT now(),
    PRIMARY KEY (target_time, issue_time, model_version)
);

-- What the model saw for each hour, so "what if" questions do not need new downloads.
CREATE TABLE IF NOT EXISTS forecast_inputs (
    target_time   timestamptz NOT NULL,
    issue_time    timestamptz NOT NULL,
    features      jsonb       NOT NULL,
    PRIMARY KEY (target_time, issue_time)
);
"""

# Running the same forecast again replaces the rows instead of adding new ones.
SAVE = """
INSERT INTO forecasts (target_time, issue_time, model_version, source, forecast_mwh)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (target_time, issue_time, model_version)
DO UPDATE SET source = EXCLUDED.source,
              forecast_mwh = EXCLUDED.forecast_mwh,
              saved_at = now()
"""

SAVE_INPUTS = """
INSERT INTO forecast_inputs (target_time, issue_time, features)
VALUES (%s, %s, %s)
ON CONFLICT (target_time, issue_time) DO UPDATE SET features = EXCLUDED.features
"""

# One row per hour: a model forecast wins over the fallback, then the newest one.
READ = """
SELECT DISTINCT ON (target_time)
       target_time AS time, forecast_mwh, source, model_version, issue_time
FROM forecasts
WHERE target_time >= %s AND target_time < %s
ORDER BY target_time, (source = 'model') DESC, saved_at DESC
"""

READ_INPUTS = """
SELECT DISTINCT ON (target_time) target_time AS time, features
FROM forecast_inputs
WHERE target_time >= %s AND target_time < %s
ORDER BY target_time, issue_time DESC
"""


def connection_settings(host: str, port: int, name: str) -> dict[str, Any]:
    """Return how to connect. User and password come from the environment, never from a file."""
    return {
        "host": host,
        "port": port,
        "dbname": name,
        "user": os.environ["POSTGRES_USER"],
        "password": os.environ["POSTGRES_PASSWORD"],
        "connect_timeout": 10,
    }


class ForecastStore:
    """Reads and writes forecasts with an open connection."""

    def __init__(self, connection: psycopg.Connection) -> None:
        self._connection = connection

    def create_tables(self) -> None:
        self._connection.execute(CREATE_TABLES)

    def save(
        self, values: pd.Series, issue_time: datetime, model_version: str, source: str
    ) -> None:
        """Save one value per hour. The index holds the start of each hour."""
        rows = [
            (time.to_pydatetime(), issue_time, model_version, source, float(value))
            for time, value in values.items()
        ]
        with self._connection.cursor() as cursor:
            cursor.executemany(SAVE, rows)

    def save_inputs(self, features: pd.DataFrame, issue_time: datetime) -> None:
        """Save what the model saw. `time` holds the start of each hour."""
        # to_json writes missing values as null. NaN is not valid in JSON.
        records = json.loads(features.drop(columns="time").to_json(orient="records"))
        rows = [
            (time.to_pydatetime(), issue_time, Jsonb(record))
            for time, record in zip(features["time"], records, strict=True)
        ]
        with self._connection.cursor() as cursor:
            cursor.executemany(SAVE_INPUTS, rows)

    def read_rows(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        """Return the best forecast for each hour from start up to, but not including, end."""
        with self._connection.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(READ, (start, end)).fetchall()

    def read(self, start: datetime, end: datetime) -> pd.DataFrame:
        """The same as `read_rows`, as a table."""
        columns = ["time", "forecast_mwh", "source", "model_version", "issue_time"]
        table = pd.DataFrame(self.read_rows(start, end), columns=columns)
        for column in ("time", "issue_time"):
            table[column] = pd.to_datetime(table[column], utc=True).dt.as_unit("us")
        return table

    def read_inputs(self, start: datetime, end: datetime) -> pd.DataFrame:
        """Return what the model saw for each hour. Empty when only the fallback was used."""
        rows = self._connection.execute(READ_INPUTS, (start, end)).fetchall()
        table = pd.DataFrame([features for _, features in rows])
        table.insert(0, "time", pd.to_datetime([time for time, _ in rows], utc=True))
        return table

    def is_alive(self) -> bool:
        return self._connection.execute("SELECT 1").fetchone() is not None


@contextmanager
def open_store(host: str, port: int, name: str) -> Iterator[ForecastStore]:
    """Open a store for one job. Everything in the block is saved together or not at all."""
    with psycopg.connect(**connection_settings(host, port, name)) as connection:
        store = ForecastStore(connection)
        store.create_tables()
        yield store

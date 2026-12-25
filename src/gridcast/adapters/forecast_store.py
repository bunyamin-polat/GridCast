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
    region        text             NOT NULL,
    target_time   timestamptz      NOT NULL,  -- start of the hour the forecast is for
    issue_time    timestamptz      NOT NULL,  -- when the forecast is made, the day before
    model_version text             NOT NULL,
    source        text             NOT NULL CHECK (source IN ('model', 'fallback')),
    forecast_mwh  double precision NOT NULL CHECK (forecast_mwh > 0),
    saved_at      timestamptz      NOT NULL DEFAULT now(),
    PRIMARY KEY (region, target_time, issue_time, model_version)
);
ALTER TABLE forecasts ADD COLUMN IF NOT EXISTS problem text;  -- why the fallback was used

-- What the model saw for each hour, so "what if" questions do not need new downloads.
CREATE TABLE IF NOT EXISTS forecast_inputs (
    region        text        NOT NULL,
    target_time   timestamptz NOT NULL,
    issue_time    timestamptz NOT NULL,
    features      jsonb       NOT NULL,
    PRIMARY KEY (region, target_time, issue_time)
);
"""

# The first tables only had New York and no region column. This runs once and changes nothing
# on a newer database.
ADD_REGION = """
DO $$
BEGIN
    IF to_regclass('forecasts') IS NOT NULL AND NOT EXISTS (
        SELECT FROM pg_attribute
        WHERE attrelid = to_regclass('forecasts') AND attname = 'region' AND NOT attisdropped
    ) THEN
        ALTER TABLE forecasts ADD COLUMN region text NOT NULL DEFAULT 'new_york';
        ALTER TABLE forecasts ALTER COLUMN region DROP DEFAULT;
        ALTER TABLE forecasts DROP CONSTRAINT forecasts_pkey;
        ALTER TABLE forecasts ADD PRIMARY KEY (region, target_time, issue_time, model_version);
    END IF;
    IF to_regclass('forecast_inputs') IS NOT NULL AND NOT EXISTS (
        SELECT FROM pg_attribute
        WHERE attrelid = to_regclass('forecast_inputs') AND attname = 'region' AND NOT attisdropped
    ) THEN
        ALTER TABLE forecast_inputs ADD COLUMN region text NOT NULL DEFAULT 'new_york';
        ALTER TABLE forecast_inputs ALTER COLUMN region DROP DEFAULT;
        ALTER TABLE forecast_inputs DROP CONSTRAINT forecast_inputs_pkey;
        ALTER TABLE forecast_inputs ADD PRIMARY KEY (region, target_time, issue_time);
    END IF;
END $$
"""

# Running the same forecast again replaces the rows instead of adding new ones.
SAVE = """
INSERT INTO forecasts
    (region, target_time, issue_time, model_version, source, forecast_mwh, problem)
VALUES (%s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (region, target_time, issue_time, model_version)
DO UPDATE SET source = EXCLUDED.source,
              forecast_mwh = EXCLUDED.forecast_mwh,
              problem = EXCLUDED.problem,
              saved_at = now()
"""

SAVE_INPUTS = """
INSERT INTO forecast_inputs (region, target_time, issue_time, features)
VALUES (%s, %s, %s, %s)
ON CONFLICT (region, target_time, issue_time) DO UPDATE SET features = EXCLUDED.features
"""

# One row per hour: a model forecast wins over the fallback, then the newest one.
READ = """
SELECT DISTINCT ON (target_time)
       target_time AS time, forecast_mwh, source, model_version, issue_time
FROM forecasts
WHERE region = %s AND target_time >= %s AND target_time < %s
ORDER BY target_time, (source = 'model') DESC, saved_at DESC
"""

READ_INPUTS = """
SELECT DISTINCT ON (target_time) target_time AS time, features
FROM forecast_inputs
WHERE region = %s AND target_time >= %s AND target_time < %s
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
    """Reads and writes the forecasts of one region with an open connection."""

    def __init__(self, connection: psycopg.Connection, region: str) -> None:
        self._connection = connection
        self._region = region

    def create_tables(self) -> None:
        self._connection.execute(ADD_REGION)
        self._connection.execute(CREATE_TABLES)

    def save(
        self,
        values: pd.Series,
        issue_time: datetime,
        model_version: str,
        source: str,
        problem: str | None = None,
    ) -> None:
        """Save one value per hour. The index holds the start of each hour."""
        rows = [
            (
                self._region,
                time.to_pydatetime(),
                issue_time,
                model_version,
                source,
                float(value),
                problem,
            )
            for time, value in values.items()
        ]
        with self._connection.cursor() as cursor:
            cursor.executemany(SAVE, rows)

    def save_inputs(self, features: pd.DataFrame, issue_time: datetime) -> None:
        """Save what the model saw. `time` holds the start of each hour."""
        # to_json writes missing values as null. NaN is not valid in JSON.
        records = json.loads(features.drop(columns="time").to_json(orient="records"))
        rows = [
            (self._region, time.to_pydatetime(), issue_time, Jsonb(record))
            for time, record in zip(features["time"], records, strict=True)
        ]
        with self._connection.cursor() as cursor:
            cursor.executemany(SAVE_INPUTS, rows)

    def read_rows(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        """Return the best forecast for each hour from start up to, but not including, end."""
        with self._connection.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(READ, (self._region, start, end)).fetchall()

    def read(self, start: datetime, end: datetime) -> pd.DataFrame:
        """The same as `read_rows`, as a table."""
        columns = ["time", "forecast_mwh", "source", "model_version", "issue_time"]
        table = pd.DataFrame(self.read_rows(start, end), columns=columns)
        for column in ("time", "issue_time"):
            table[column] = pd.to_datetime(table[column], utc=True).dt.as_unit("us")
        return table

    def read_inputs(self, start: datetime, end: datetime) -> pd.DataFrame:
        """Return what the model saw for each hour. Empty when only the fallback was used."""
        rows = self._connection.execute(READ_INPUTS, (self._region, start, end)).fetchall()
        table = pd.DataFrame([features for _, features in rows])
        table.insert(0, "time", pd.to_datetime([time for time, _ in rows], utc=True))
        return table

    def is_alive(self) -> bool:
        return self._connection.execute("SELECT 1").fetchone() is not None


@contextmanager
def open_store(region: str, host: str, port: int, name: str) -> Iterator[ForecastStore]:
    """Open the store of one region for one job.

    Everything in the block is saved together or not at all.
    """
    with psycopg.connect(**connection_settings(host, port, name)) as connection:
        store = ForecastStore(connection, region)
        store.create_tables()
        yield store

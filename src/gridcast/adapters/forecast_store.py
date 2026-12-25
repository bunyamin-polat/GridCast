"""Stores forecasts in Postgres."""

import os
from datetime import datetime
from types import TracebackType
from typing import Self

import pandas as pd
import psycopg

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS forecasts (
    target_time   timestamptz      NOT NULL,  -- start of the hour the forecast is for
    issue_time    timestamptz      NOT NULL,  -- when the forecast is made: 10:00 the day before
    model_version text             NOT NULL,
    source        text             NOT NULL CHECK (source IN ('model', 'fallback')),
    forecast_mwh  double precision NOT NULL CHECK (forecast_mwh > 0),
    saved_at      timestamptz      NOT NULL DEFAULT now(),
    PRIMARY KEY (target_time, issue_time, model_version)
)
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

# One row per hour: a model forecast wins over the fallback, then the newest one.
READ = """
SELECT DISTINCT ON (target_time)
       target_time AS time, forecast_mwh, source, model_version, issue_time
FROM forecasts
WHERE target_time >= %s AND target_time < %s
ORDER BY target_time, (source = 'model') DESC, saved_at DESC
"""


class ForecastStore:
    """Use it in a `with` block. Everything in the block is saved together or not at all."""

    def __init__(self, host: str, port: int, name: str) -> None:
        self._connection = psycopg.connect(
            host=host,
            port=port,
            dbname=name,
            user=os.environ["POSTGRES_USER"],
            password=os.environ["POSTGRES_PASSWORD"],
            connect_timeout=10,
        )
        self._connection.execute(CREATE_TABLE)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._connection.__exit__(kind, error, trace)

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

    def read(self, start: datetime, end: datetime) -> pd.DataFrame:
        """Return the best forecast for each hour from start up to, but not including, end."""
        cursor = self._connection.execute(READ, (start, end))
        names = [column.name for column in cursor.description]
        table = pd.DataFrame(cursor.fetchall(), columns=names)
        for column in ("time", "issue_time"):
            table[column] = pd.to_datetime(table[column], utc=True).dt.as_unit("us")
        return table

"""Stores forecasts in Postgres."""

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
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
-- The real demand is between these two 8 out of 10 times. Empty for the fallback.
ALTER TABLE forecasts ADD COLUMN IF NOT EXISTS low_mwh double precision;
ALTER TABLE forecasts ADD COLUMN IF NOT EXISTS high_mwh double precision;

-- What the model saw for each hour, so "what if" questions do not need new downloads.
CREATE TABLE IF NOT EXISTS forecast_inputs (
    region        text        NOT NULL,
    target_time   timestamptz NOT NULL,
    issue_time    timestamptz NOT NULL,
    features      jsonb       NOT NULL,
    PRIMARY KEY (region, target_time, issue_time)
);

-- What the dashboard needs to know about each region.
CREATE TABLE IF NOT EXISTS regions (
    region            text PRIMARY KEY,
    name              text NOT NULL,
    timezone          text NOT NULL,
    normal_delay_days int  NOT NULL  -- how old the newest full day of demand normally is
);

-- What really happened, next to the forecasts of others. Values can be corrected later.
CREATE TABLE IF NOT EXISTS actuals (
    region       text             NOT NULL,
    target_time  timestamptz      NOT NULL,
    demand_mwh   double precision,  -- empty until it is published
    naive_mwh    double precision,
    operator_mwh double precision,
    PRIMARY KEY (region, target_time)
);
-- The error that is normal for the model in this month.
ALTER TABLE actuals ADD COLUMN IF NOT EXISTS expected_error double precision;

-- Inputs of a forecast that are outside everything the model has learned from.
CREATE TABLE IF NOT EXISTS unseen_inputs (
    region     text             NOT NULL,
    target_day date             NOT NULL,
    feature    text             NOT NULL,
    hours      int              NOT NULL,
    value      double precision NOT NULL,
    limit_seen double precision NOT NULL,
    PRIMARY KEY (region, target_day, feature)
);

-- The newest demand that was published each time a job looked. After some weeks, this shows how
-- late the source really is, and which lag is safe.
CREATE TABLE IF NOT EXISTS demand_arrivals (
    region      text        NOT NULL,
    checked_at  timestamptz NOT NULL,
    newest_hour timestamptz NOT NULL,  -- start of the newest hour with a value
    PRIMARY KEY (region, checked_at)
);

-- Forecasts of a model that only runs in the background. They have their own table, so they can
-- never be shown as the real forecast.
CREATE TABLE IF NOT EXISTS shadow_forecasts (
    region        text             NOT NULL,
    target_time   timestamptz      NOT NULL,
    issue_time    timestamptz      NOT NULL,
    model_version text             NOT NULL,
    forecast_mwh  double precision NOT NULL,
    saved_at      timestamptz      NOT NULL DEFAULT now(),
    PRIMARY KEY (region, target_time, issue_time, model_version)
);
"""

# The issue time is always 10:00 the day before, so the day itself begins 14 hours later. A
# forecast that was saved after that is a calculation about the past, not what we really said.
IN_TIME = "saved_at < issue_time + interval '14 hours'"

CREATE_VIEWS = f"""
-- One row per hour. A forecast that was made in time always wins, so the past never changes. Then
-- a model forecast wins over the fallback, then the newest one.
CREATE OR REPLACE VIEW best_forecasts AS
SELECT DISTINCT ON (region, target_time)
       region, target_time, forecast_mwh, source, model_version, issue_time, saved_at, problem
FROM forecasts
ORDER BY region, target_time, ({IN_TIME}) DESC, (source = 'model') DESC, saved_at DESC;

-- One row per local day with known demand. All errors use the same hours.
CREATE OR REPLACE VIEW daily_errors AS
SELECT region,
       (target_time AT TIME ZONE timezone)::date AS day,
       count(*)                                  AS hours,
       avg(demand_mwh)                           AS average_demand,
       avg(abs(forecast_mwh - demand_mwh))       AS model_error,
       avg(abs(naive_mwh - demand_mwh))          AS naive_error,
       avg(abs(operator_mwh - demand_mwh))       AS operator_error,
       bool_or(source = 'fallback')              AS used_fallback,
       avg(expected_error)                       AS expected_error
FROM actuals
JOIN best_forecasts USING (region, target_time)
JOIN regions USING (region)
WHERE demand_mwh IS NOT NULL
GROUP BY 1, 2;

-- How old the newest full day was when the daily forecast was made: 1 means yesterday. Checks
-- before 10:00 are left out, because more data can still arrive before the forecast.
CREATE OR REPLACE VIEW demand_delays AS
SELECT DISTINCT ON (region, day)
       region, day, checked_at, day - newest_day AS days_behind
FROM (
    SELECT region, checked_at,
           (checked_at AT TIME ZONE timezone)::date                                AS day,
           ((newest_hour + interval '1 hour') AT TIME ZONE timezone)::date - 1     AS newest_day
    FROM demand_arrivals JOIN regions USING (region)
    WHERE (checked_at AT TIME ZONE timezone)::time >= '10:00'
) AS checks
ORDER BY region, day, checked_at;

-- The model in use and the model in the background, on the same hours.
CREATE OR REPLACE VIEW shadow_errors AS
SELECT region,
       (target_time AT TIME ZONE timezone)::date AS day,
       shadow.model_version                      AS shadow_version,
       count(*)                                  AS hours,
       avg(demand_mwh)                           AS average_demand,
       avg(abs(best.forecast_mwh - demand_mwh))   AS model_error,
       avg(abs(shadow.forecast_mwh - demand_mwh)) AS shadow_error
FROM shadow_forecasts AS shadow
JOIN best_forecasts AS best USING (region, target_time, issue_time)
JOIN actuals USING (region, target_time)
JOIN regions USING (region)
WHERE demand_mwh IS NOT NULL AND best.source = 'model'
GROUP BY 1, 2, 3;
"""

# Two jobs can start at the same moment. The lock makes one wait until the other is done.
LOCK = "SELECT pg_advisory_xact_lock(hashtext('gridcast tables'))"

# Running the same forecast again replaces the rows instead of adding new ones.
SAVE = """
INSERT INTO forecasts
    (region, target_time, issue_time, model_version, source, forecast_mwh, problem, low_mwh,
     high_mwh)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (region, target_time, issue_time, model_version)
DO UPDATE SET source = EXCLUDED.source,
              forecast_mwh = EXCLUDED.forecast_mwh,
              problem = EXCLUDED.problem,
              low_mwh = EXCLUDED.low_mwh,
              high_mwh = EXCLUDED.high_mwh,
              saved_at = now()
"""

SAVE_SHADOW = """
INSERT INTO shadow_forecasts (region, target_time, issue_time, model_version, forecast_mwh)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (region, target_time, issue_time, model_version)
DO UPDATE SET forecast_mwh = EXCLUDED.forecast_mwh, saved_at = now()
"""

# Only full days, like everywhere else.
READ_SHADOW = """
SELECT shadow_version, count(*) AS days,
       count(*) FILTER (WHERE shadow_error < model_error) AS better,
       sum(model_error * hours) / sum(hours)  AS model_error,
       sum(shadow_error * hours) / sum(hours) AS shadow_error
FROM shadow_errors WHERE region = %s AND hours >= 23
GROUP BY shadow_version ORDER BY max(day) DESC LIMIT 1
"""

SAVE_INPUTS = """
INSERT INTO forecast_inputs (region, target_time, issue_time, features)
VALUES (%s, %s, %s, %s)
ON CONFLICT (region, target_time, issue_time) DO UPDATE SET features = EXCLUDED.features
"""

# The range is read as JSON, because the first job of a new version adds its columns. Until then,
# the API already runs, and the range is simply empty. The view stays as it is, so an older
# version of the jobs can still replace it with its own.
READ = """
SELECT target_time AS time, best.forecast_mwh, source, model_version, issue_time,
       (features ->> 'temperature_c')::float AS temperature_c,
       (to_jsonb(row) ->> 'low_mwh')::float AS low_mwh,
       (to_jsonb(row) ->> 'high_mwh')::float AS high_mwh
FROM best_forecasts AS best
JOIN forecasts AS row USING (region, target_time, issue_time, model_version, source)
LEFT JOIN forecast_inputs USING (region, target_time, issue_time)
WHERE region = %s AND target_time >= %s AND target_time < %s
ORDER BY target_time
"""

SAVE_REGION = """
INSERT INTO regions (region, name, timezone, normal_delay_days) VALUES (%s, %s, %s, %s)
ON CONFLICT (region) DO UPDATE SET name = EXCLUDED.name,
                                   timezone = EXCLUDED.timezone,
                                   normal_delay_days = EXCLUDED.normal_delay_days
"""

SAVE_ACTUALS = """
INSERT INTO actuals
    (region, target_time, demand_mwh, naive_mwh, operator_mwh, expected_error)
VALUES (%s, %s, %s, %s, %s, %s)
ON CONFLICT (region, target_time) DO UPDATE SET demand_mwh = EXCLUDED.demand_mwh,
                                                naive_mwh = EXCLUDED.naive_mwh,
                                                operator_mwh = EXCLUDED.operator_mwh,
                                                expected_error = EXCLUDED.expected_error
"""

SAVE_UNSEEN = """
INSERT INTO unseen_inputs (region, target_day, feature, hours, value, limit_seen)
VALUES (%s, %s, %s, %s, %s, %s)
"""

# Only full days that came after the training of the model in use.
READ_RECENT_ERRORS = """
SELECT count(*) AS days,
       sum(model_error * hours) / sum(hours)    AS model_error,
       sum(naive_error * hours) / sum(hours)    AS naive_error,
       sum(expected_error * hours) / sum(hours) AS expected_error
FROM (
    SELECT * FROM daily_errors
    WHERE region = %s AND day >= %s AND hours >= 23
    ORDER BY day DESC LIMIT %s
) AS newest
"""

# The newest full days with known demand.
READ_PERFORMANCE = """
SELECT min(day) AS first_day, max(day) AS last_day, count(*) AS days,
       sum(model_error * hours) / sum(hours)                         AS model_error,
       sum(model_error * hours) / sum(average_demand * hours)        AS model_share,
       sum(naive_error * hours) / sum(average_demand * hours)        AS naive_share
FROM (
    SELECT * FROM daily_errors WHERE region = %s AND hours >= 23 ORDER BY day DESC LIMIT %s
) AS newest
"""

READ_KNOWN_HOURS = f"""
SELECT target_time AS time, forecast_mwh, demand_mwh, NOT ({IN_TIME}) AS calculated_later
FROM best_forecasts JOIN actuals USING (region, target_time)
WHERE region = %s AND target_time >= %s AND target_time < %s
ORDER BY target_time
"""

READ_SHARE_IN_RANGE = """
SELECT avg((demand_mwh BETWEEN low_mwh AND high_mwh)::int)::float
FROM best_forecasts JOIN forecasts USING (region, target_time, issue_time, model_version)
JOIN actuals USING (region, target_time)
WHERE region = %s AND target_time >= %s AND demand_mwh IS NOT NULL AND low_mwh IS NOT NULL
"""

# Demand can arrive days after the forecast. The first hour that still waits for it.
READ_FIRST_WAITING = """
SELECT min(target_time) FROM forecasts LEFT JOIN actuals USING (region, target_time)
WHERE region = %s AND demand_mwh IS NULL
"""

READ_IN_TIME = f"SELECT DISTINCT issue_time FROM forecasts WHERE region = %s AND {IN_TIME}"

READ_AVERAGE = """
SELECT avg(forecast_mwh) FROM best_forecasts
WHERE region = %s AND target_time >= %s AND target_time < %s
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
        """Create or update the tables and views. Safe to run again."""
        for statement in (LOCK, CREATE_TABLES, CREATE_VIEWS):
            self._connection.execute(statement)

    def save(
        self,
        values: pd.Series,
        issue_time: datetime,
        model_version: str,
        source: str,
        problem: str | None = None,
        limits: pd.DataFrame | None = None,
    ) -> None:
        """Save one value per hour. The index holds the start of each hour, also in `limits`."""
        likely = {} if limits is None else limits[["low_mwh", "high_mwh"]].T.to_dict("list")
        rows = [
            (
                self._region,
                time.to_pydatetime(),
                issue_time,
                model_version,
                source,
                float(value),
                problem,
                *likely.get(time, (None, None)),
            )
            for time, value in values.items()
        ]
        with self._connection.cursor() as cursor:
            cursor.executemany(SAVE, rows)

    def save_shadow(self, values: pd.Series, issue_time: datetime, model_version: str) -> None:
        """Store what the model in the background says, away from the real forecasts."""
        rows = [
            (self._region, time.to_pydatetime(), issue_time, model_version, float(value))
            for time, value in values.items()
        ]
        with self._connection.cursor() as cursor:
            cursor.executemany(SAVE_SHADOW, rows)

    def read_shadow_result(self) -> dict[str, Any] | None:
        """Compare the newest model in the background with the model in use, on full days."""
        with self._connection.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(READ_SHADOW, (self._region,)).fetchone()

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

    def save_region(self, name: str, timezone: str, normal_delay_days: int) -> None:
        """Save what the dashboard shows about this region."""
        values = (self._region, name, timezone, normal_delay_days)
        self._connection.execute(SAVE_REGION, values)

    def save_actuals(self, table: pd.DataFrame) -> None:
        """Save demand and the forecasts of others. The index holds the start of each hour."""
        columns = ["demand_mwh", "naive_mwh", "operator_mwh", "expected_error"]
        rows = [
            (self._region, time.to_pydatetime(), *(None if pd.isna(x) else float(x) for x in row))
            for time, *row in table.reindex(columns=columns).itertuples()
        ]
        with self._connection.cursor() as cursor:
            cursor.executemany(SAVE_ACTUALS, rows)

    def save_arrival(self, newest_hour: datetime, checked_at: datetime) -> None:
        """Remember which demand was the newest at this moment."""
        self._connection.execute(
            "INSERT INTO demand_arrivals (region, checked_at, newest_hour) VALUES (%s, %s, %s)"
            " ON CONFLICT DO NOTHING",
            (self._region, checked_at, newest_hour),
        )

    def save_unseen(self, day: date, unseen: pd.DataFrame) -> None:
        """Replace the unusual inputs that were found for one forecast day."""
        self._connection.execute(
            "DELETE FROM unseen_inputs WHERE region = %s AND target_day = %s", (self._region, day)
        )
        rows = [
            (self._region, day, row.feature, row.hours, float(row.value), float(row.limit_seen))
            for row in unseen.itertuples()
        ]
        with self._connection.cursor() as cursor:
            cursor.executemany(SAVE_UNSEEN, rows)

    def read_recent_errors(self, first: date, days: int) -> dict[str, Any]:
        """Return the average errors of the newest known days, from `first` on."""
        with self._connection.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(READ_RECENT_ERRORS, (self._region, first, days)).fetchone()

    def read_rows(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        """Return the best forecast for each hour from start up to, but not including, end."""
        with self._connection.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(READ, (self._region, start, end)).fetchall()

    def read_performance(self, days: int) -> dict[str, Any]:
        """Return the average errors of the newest full days with known demand."""
        with self._connection.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(READ_PERFORMANCE, (self._region, days)).fetchone()

    def read_known_hours(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        """Return forecast and demand for each hour. Demand can still be missing."""
        with self._connection.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(READ_KNOWN_HOURS, (self._region, start, end)).fetchall()

    def read_share_in_range(self, start: datetime) -> float | None:
        """Return the share of real values inside the range since `start`, when there are any."""
        return self._connection.execute(READ_SHARE_IN_RANGE, (self._region, start)).fetchone()[0]

    def read_first_waiting(self) -> datetime | None:
        """Return the oldest hour with a forecast but without real demand."""
        return self._connection.execute(READ_FIRST_WAITING, (self._region,)).fetchone()[0]

    def read_issued_in_time(self) -> set[datetime]:
        """Return the issue times of all forecasts that were made before their day began."""
        rows = self._connection.execute(READ_IN_TIME, (self._region,)).fetchall()
        return {issue_time for (issue_time,) in rows}

    def read_average(self, start: datetime, end: datetime) -> float | None:
        """Return the average forecast between two moments."""
        return self._connection.execute(READ_AVERAGE, (self._region, start, end)).fetchone()[0]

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
        """Tell whether the database answers."""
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

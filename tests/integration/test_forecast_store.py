"""These tests use a real Postgres, in a separate schema that is removed afterwards."""

import os
from collections.abc import Iterator
from contextlib import AbstractContextManager
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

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


def open_store(region: str = "new_york") -> AbstractContextManager[ForecastStore]:
    return connect(region, "localhost", 5434, "gridcast")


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


@pytest.mark.usefixtures("_schema")
def test_regions_do_not_see_each_other() -> None:
    features = pd.DataFrame({"time": HOURS, "hour": [0, 1, 2]})
    for region, first in (("new_york", 100.0), ("zurich", 5.0)):
        with open_store(region) as store:
            store.save(values(first), ISSUE, "1", "model")
            store.save_inputs(features.assign(hour=first), ISSUE)

    for region, first in (("new_york", 100.0), ("zurich", 5.0)):
        with open_store(region) as store:
            assert store.read(HOURS[0], HOURS[1])["forecast_mwh"].tolist() == [first]
            assert store.read_inputs(HOURS[0], HOURS[1])["hour"].tolist() == [first]


@pytest.mark.usefixtures("_schema")
def test_old_tables_get_a_region_and_keep_their_rows() -> None:
    old = f"""
        CREATE TABLE {SCHEMA}.forecasts (
            target_time timestamptz NOT NULL, issue_time timestamptz NOT NULL,
            model_version text NOT NULL, source text NOT NULL,
            forecast_mwh double precision NOT NULL, saved_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (target_time, issue_time, model_version));
        CREATE TABLE {SCHEMA}.forecast_inputs (
            target_time timestamptz NOT NULL, issue_time timestamptz NOT NULL,
            features jsonb NOT NULL, PRIMARY KEY (target_time, issue_time));
        INSERT INTO {SCHEMA}.forecasts VALUES
            ('{HOURS[0]}', '{ISSUE}', '1', 'model', 123);
        INSERT INTO {SCHEMA}.forecast_inputs VALUES ('{HOURS[0]}', '{ISSUE}', '{{"hour": 7}}');
    """
    run_sql(old)

    for _ in range(2):  # the second time there is nothing left to change
        with open_store("new_york") as store:
            assert store.read(HOURS[0], HOURS[1])["forecast_mwh"].tolist() == [123.0]
            assert store.read_inputs(HOURS[0], HOURS[1])["hour"].tolist() == [7]
    with open_store("zurich") as store:
        assert store.read(HOURS[0], HOURS[1]).empty
        store.save(values(5.0), ISSUE, "1", "model")  # the same hour and version, another region


@pytest.mark.usefixtures("_schema")
def test_the_reason_for_a_fallback_is_kept() -> None:
    with open_store() as store:
        store.save(values(100.0), ISSUE, "naive", "fallback", "ConnectionError: no weather")
        rows = store._connection.execute("SELECT DISTINCT problem FROM forecasts").fetchall()

    assert rows == [("ConnectionError: no weather",)]


@pytest.mark.usefixtures("_schema")
def test_daily_errors_compare_the_same_known_hours() -> None:
    actuals = pd.DataFrame(
        {"demand_mwh": [100.0, 100.0, None], "naive_mwh": [120.0, 120.0, 0.0]}, index=HOURS
    )
    with open_store() as store:
        store.save_region("New York State", "America/New_York", 1)
        store.save(values(110.0), ISSUE, "1", "model")
        store.save_actuals(actuals)
        store.save_actuals(actuals)  # running it again changes nothing
        rows = store._connection.execute(
            "SELECT day::text, hours, model_error, naive_error, operator_error, used_fallback"
            " FROM daily_errors"
        ).fetchall()

    # The forecasts were 110 and 111. The third hour has no demand yet.
    assert rows == [("2026-01-01", 2, 10.5, 20.0, None, False)]


@pytest.mark.usefixtures("_schema")
def test_recent_errors_and_unseen_inputs() -> None:
    hours = pd.date_range("2026-01-01 05:00", periods=72, freq="h", tz="UTC", unit="us")
    table = pd.DataFrame({"demand_mwh": 100.0, "naive_mwh": 130.0, "expected_error": 5.0}, hours)
    unseen = pd.DataFrame(
        [{"feature": "temperature_c", "hours": 3, "value": 40.0, "limit_seen": 38.0}]
    )
    with open_store() as store:
        store.save_region("New York State", "America/New_York", 1)
        store.save(pd.Series(110.0, index=hours), ISSUE, "1", "model")
        store.save_actuals(table)
        recent = store.read_recent_errors(date(2026, 1, 2), 28)
        performance = store.read_performance(days=2)
        known = store.read_known_hours(hours[0], hours[2])
        average = store.read_average(hours[0], hours[-1])
        store.save_unseen(date(2026, 1, 2), unseen)
        store.save_unseen(date(2026, 1, 2), unseen.head(0))  # nothing unusual any more
        left = store._connection.execute("SELECT count(*) FROM unseen_inputs").fetchone()

    assert recent == {"days": 2, "model_error": 10, "naive_error": 30, "expected_error": 5}
    assert left == (0,)
    assert (performance["first_day"], performance["days"]) == (date(2026, 1, 2), 2)
    assert (performance["model_share"], performance["naive_share"]) == (0.1, 0.3)
    assert [row["demand_mwh"] for row in known] == [100, 100]
    assert average == 110


@pytest.mark.usefixtures("_schema")
def test_delay_of_the_newest_demand() -> None:
    zurich = ZoneInfo("Europe/Zurich")
    # The newest full day is 18 December: its last hour starts at 23:00.
    newest = datetime(2026, 12, 18, 23, tzinfo=zurich)
    checks = {
        datetime(2026, 12, 22, 0, 30, tzinfo=zurich): newest - timedelta(days=1),  # too early
        datetime(2026, 12, 22, 10, tzinfo=zurich): newest,
        datetime(2026, 12, 22, 11, 30, tzinfo=zurich): newest + timedelta(days=1),  # after it
        # Half of the next day has arrived, so the newest full day stays the same.
        datetime(2026, 12, 23, 10, tzinfo=zurich): newest + timedelta(hours=12),
    }
    with open_store("zurich") as store:
        store.save_region("City of Zurich", "Europe/Zurich", 7)
        for checked_at, hour in checks.items():
            store.save_arrival(hour, checked_at)
        rows = store._connection.execute(
            "SELECT day::text, days_behind FROM demand_delays ORDER BY day"
        ).fetchall()

    assert rows == [("2026-12-22", 4), ("2026-12-23", 5)]


@pytest.mark.usefixtures("_schema")
def test_a_forecast_from_the_background_is_never_the_real_one() -> None:
    hours = pd.date_range("2026-01-01 05:00", periods=24, freq="h", tz="UTC", unit="us")
    with open_store() as store:
        store.save_region("New York State", "America/New_York", 1)
        store.save(pd.Series(110.0, index=hours), ISSUE, "6", "model")
        assert store.read_shadow_result() is None

        # Saved later, and by a newer version.
        store.save_shadow(pd.Series(95.0, index=hours), ISSUE, "7")
        store.save_shadow(pd.Series(97.0, index=hours), ISSUE, "7")  # running it again
        shown = store.read_rows(hours[0].to_pydatetime(), hours[-1].to_pydatetime())
        store.save_actuals(pd.DataFrame({"demand_mwh": 100.0}, hours))
        result = store.read_shadow_result()

    assert {(row["forecast_mwh"], row["model_version"]) for row in shown} == {(110.0, "6")}
    assert result == {
        "shadow_version": "7",
        "days": 1,
        "better": 1,
        "model_error": 10,
        "shadow_error": 3,
    }

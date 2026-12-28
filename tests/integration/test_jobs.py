"""Runs the daily jobs from start to end, with a real database and a real model registry."""

from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from typing import Any

import pandas as pd
import pytest
from mlflow.exceptions import MlflowException

from gridcast.adapters.forecast_store import open_store
from gridcast.core.calendar import hours_in_days
from gridcast.jobs import sources
from gridcast.jobs.forecasting import (
    forecast_if_missing,
    read_forecasts_to_compare,
    run_backfill,
    run_comparison,
    run_forecast,
)
from gridcast.jobs.retraining import (
    needs_new_model,
    retrain_if_needed,
    run_retraining,
    run_shadow_training,
)
from gridcast.jobs.training import run_training

BOTH_REGIONS = pytest.mark.parametrize("region", ["new_york", "zurich"])
MakeWorld = Callable[..., Any]
TODAY = date(2026, 10, 20)

pytestmark = pytest.mark.usefixtures("_schema")


def query(world: Any, statement: str) -> list[tuple]:  # noqa: ANN401
    with open_store(world.config.region.key, **world.config.database.model_dump()) as store:
        cursor = store._connection.execute(statement)
        return cursor.fetchall() if cursor.description else []


def read_day(world: Any, day: date) -> pd.DataFrame:  # noqa: ANN401
    hours = hours_in_days(day, day, world.config.timezone)
    with open_store(world.config.region.key, **world.config.database.model_dump()) as store:
        return store.read(hours[0], hours[-1] + pd.Timedelta(hours=1))


def make_forecast(world: Any, day: date) -> None:  # noqa: ANN401
    """Make the forecast on `day` for the day after, and store it in the evening of `day`."""
    world.now = datetime.combine(day, time(12), tzinfo=world.config.timezone)
    run_forecast(world.config)
    store_in_time(world)


def store_in_time(world: Any) -> None:  # noqa: ANN401
    """The database has a real clock. Pretend that it was already the morning of the forecast."""
    query(
        world,
        "UPDATE forecasts SET saved_at = issue_time + interval '1 hour' WHERE saved_at"
        " > now() - interval '1 minute'",
    )


@BOTH_REGIONS
def test_the_daily_forecast_is_stored_for_every_hour_of_tomorrow(
    make_world: MakeWorld, region: str
) -> None:
    world = make_world(region, TODAY)
    world.change_day = TODAY + timedelta(days=30)  # people behave as before
    version = world.train_champion()

    run_forecast(world.config)

    saved = read_day(world, TODAY + timedelta(days=1))
    assert len(saved) == 24
    assert saved["source"].unique().tolist() == ["model"]
    assert saved["model_version"].unique().tolist() == [version]
    real = world.demand(TODAY + timedelta(days=1), TODAY + timedelta(days=1))["demand_mwh"]
    assert (saved["forecast_mwh"] - real).abs().mean() < 0.1 * real.mean()
    # This version has no model for the range. That must not stop the forecast.
    assert query(world, "SELECT count(low_mwh) FROM forecasts") == [(0,)]
    assert query(world, "SELECT count(*) FROM forecast_inputs") == [(24,)]
    assert query(world, "SELECT count(*) FROM demand_arrivals") == [(1,)]


def test_every_model_forecasts_with_the_weather_it_was_trained_with(make_world: MakeWorld) -> None:
    """The model in use is older than the settings, and the one in the background is new."""
    world = make_world("new_york", TODAY, older_weather_is_colder_by=10)
    world.change_day = TODAY + timedelta(days=30)
    world.train_champion(before_there_was_a_choice=True)
    models = world.config.models.model_copy(update={"shadow": "xgboost"})
    world.config = world.config.model_copy(update={"models": models})
    run_shadow_training(world.config)
    tomorrow = TODAY + timedelta(days=1)
    real = world.demand(tomorrow, tomorrow)["demand_mwh"].mean()

    run_forecast(world.config)

    # With the wrong weather, the error is about 10%.
    [[(used,)], [(background,)]] = (
        query(world, f"SELECT avg(forecast_mwh) FROM {table}")
        for table in ("forecasts", "shadow_forecasts")
    )
    assert used == pytest.approx(real, rel=0.04)
    assert background == pytest.approx(real, rel=0.04)

    # Past days are forecast with the same weather.
    run_backfill(world.config)
    yesterday = TODAY - timedelta(days=1)
    known = world.demand(yesterday, yesterday)["demand_mwh"].mean()
    assert read_day(world, yesterday)["forecast_mwh"].mean() == pytest.approx(known, rel=0.04)


@BOTH_REGIONS
def test_a_missed_forecast_is_made_later_the_same_day(make_world: MakeWorld, region: str) -> None:
    """At 10:00 the computer was off."""
    world = make_world(region, TODAY)
    world.train_champion()
    count = "SELECT count(*), count(DISTINCT issue_time) FROM forecasts"

    def look_at(day: date, hour: int) -> list[tuple]:
        world.now = datetime.combine(day, time(hour, 5), tzinfo=world.config.timezone)
        forecast_if_missing(world.config)
        store_in_time(world)
        return query(world, count)

    assert look_at(TODAY, 9) == [(0, 0)]  # too early, the normal job comes at 10:00
    assert look_at(TODAY, 16) == [(24, 1)]
    saved = query(world, "SELECT DISTINCT xmin::text FROM forecasts")
    assert look_at(TODAY, 17) == [(24, 1)]  # it is there now
    assert query(world, "SELECT DISTINCT xmin::text FROM forecasts") == saved
    assert look_at(TODAY + timedelta(days=1), 11) == [(48, 2)]


def test_a_range_comes_with_the_forecast(make_world: MakeWorld) -> None:
    world = make_world("new_york", TODAY)
    world.change_day = TODAY + timedelta(days=30)
    run_training(world.config)
    world.registry.promote()
    make_forecast(world, TODAY)

    tomorrow = TODAY + timedelta(days=1)
    hours = hours_in_days(tomorrow, tomorrow, world.config.timezone)
    with open_store("new_york", **world.config.database.model_dump()) as store:
        rows = store.read_rows(hours[0], hours[-1] + pd.Timedelta(hours=1))
        assert store.read_share_in_range(hours[0]) is None  # nothing is known yet
    assert len(rows) == 24
    assert all(row["low_mwh"] <= row["forecast_mwh"] <= row["high_mwh"] for row in rows)

    world.now += timedelta(days=3)
    run_comparison(world.config)
    with open_store("new_york", **world.config.database.model_dump()) as store:
        assert 0 <= store.read_share_in_range(hours[0]) <= 1


def test_without_weather_the_simple_forecast_is_stored(
    make_world: MakeWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = make_world("new_york", TODAY)
    world.train_champion()

    def fail(*_: object, **__: object) -> None:
        raise ConnectionError("the weather service is down")

    monkeypatch.setattr(sources, "_download_points", fail)
    run_forecast(world.config)

    saved = read_day(world, TODAY + timedelta(days=1))
    assert (len(saved), saved["source"].unique().tolist()) == (24, ["fallback"])
    problems = query(world, "SELECT DISTINCT problem FROM forecasts")
    assert problems == [("ConnectionError: the weather service is down",)]


@BOTH_REGIONS
def test_late_demand_is_compared_even_after_a_new_model_came(
    make_world: MakeWorld, region: str
) -> None:
    """A new model has no days of its own yet, but the forecasts before it still wait."""
    world = make_world(region, TODAY)
    world.train_champion()
    make_forecast(world, TODAY)
    run_comparison(world.config)  # nothing is known about tomorrow yet
    assert query(world, "SELECT count(*) FROM daily_errors") == [(0,)]

    # The next day, a model that was trained until yesterday comes into use.
    world.now += timedelta(days=1)
    registry = world.registry
    champion = registry.find("champion")
    registry._client.set_model_version_tag(
        world.config.registry.model_name,
        champion,
        "trained_until",
        (world.now.date() - timedelta(days=1)).isoformat(),
    )
    run_comparison(world.config)

    # Demand arrives a day later in New York and more than a week later in Zurich.
    world.now += timedelta(days=9)
    run_comparison(world.config)

    days = query(world, "SELECT day, hours, expected_error FROM daily_errors")
    assert days == [(TODAY + timedelta(days=1), 24, 100)]


def test_the_real_errors_are_stored_while_mlflow_is_down(
    make_world: MakeWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = make_world("new_york", TODAY)
    world.train_champion()
    make_forecast(world, TODAY)
    world.now += timedelta(days=3)
    normal = world.config
    # A real address where nothing answers.
    monkeypatch.setenv("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "0")
    registry = normal.registry.model_copy(update={"tracking_uri": "http://localhost:1"})
    without_mlflow = normal.model_copy(update={"registry": registry})
    errors = "SELECT hours, model_error > 0, expected_error FROM daily_errors"

    run_comparison(without_mlflow)
    assert query(world, errors) == [(24, True, None)]

    # Somebody still has to hear about it: this job fails, and that sends an alert.
    with pytest.raises(MlflowException):
        retrain_if_needed(without_mlflow)

    # The next comparison adds what was missing, and a new problem does not remove it again.
    run_comparison(normal)
    assert query(world, errors) == [(24, True, 100)]
    run_comparison(without_mlflow)
    assert query(world, errors) == [(24, True, 100)]


def test_a_region_without_a_model_compares_the_simple_forecast(make_world: MakeWorld) -> None:
    """This happens when the first model of a region does not pass the gate."""
    world = make_world("new_york", TODAY)
    make_forecast(world, TODAY)
    assert read_day(world, TODAY + timedelta(days=1))["source"].unique().tolist() == ["fallback"]
    world.now += timedelta(days=3)

    run_comparison(world.config)

    errors = query(world, "SELECT hours, used_fallback, expected_error FROM daily_errors")
    assert errors == [(24, True, None)]
    assert not needs_new_model(world.config)


def test_days_without_an_expected_error_do_not_lower_it(make_world: MakeWorld) -> None:
    """Otherwise a good week would look bad, and a new model would compete for no reason."""
    world = make_world("new_york", TODAY)
    world.train_champion()
    for day in range(2):
        make_forecast(world, TODAY + timedelta(days=day))
    world.now += timedelta(days=3)
    run_comparison(world.config)
    query(
        world,
        "UPDATE actuals SET expected_error = NULL WHERE target_time < (SELECT min(target_time)"
        " + interval '24 hours' FROM actuals)",
    )

    with open_store("new_york", **world.config.database.model_dump()) as store:
        recent = store.read_recent_errors(TODAY, days=28)

    assert (recent["days"], recent["expected_error"]) == (2, 100)


def test_an_hour_that_never_arrives_does_not_make_every_day_slower(make_world: MakeWorld) -> None:
    world = make_world("new_york", TODAY)
    world.train_champion()
    make_forecast(world, TODAY)  # its demand is never compared

    world.now += timedelta(days=30)
    assert len(read_forecasts_to_compare(world.config)) == 24
    world.now += timedelta(days=60)
    assert read_forecasts_to_compare(world.config).empty


def test_corrected_demand_replaces_the_first_value(make_world: MakeWorld) -> None:
    world = make_world("new_york", TODAY)
    world.change_day = TODAY + timedelta(days=30)
    world.train_champion()
    make_forecast(world, TODAY)
    world.now += timedelta(days=3)
    run_comparison(world.config)
    before = query(world, "SELECT sum(demand_mwh) FROM actuals")

    world.change_day = TODAY  # the source now says that people used more
    run_comparison(world.config)

    assert query(world, "SELECT sum(demand_mwh) FROM actuals") > before


def test_a_forecast_made_in_time_is_never_replaced_later(make_world: MakeWorld) -> None:
    world = make_world("new_york", TODAY)
    world.train_champion()
    make_forecast(world, TODAY)
    tomorrow = TODAY + timedelta(days=1)
    first = read_day(world, tomorrow)
    inputs = query(world, "SELECT * FROM forecast_inputs ORDER BY target_time")

    # Three days later, another model calculates all past days again.
    world.now += timedelta(days=3)
    world.change_day = TODAY - timedelta(days=30)
    world.train_champion()
    run_backfill(world.config)

    pd.testing.assert_frame_equal(read_day(world, tomorrow), first)
    after = query(
        world,
        "SELECT * FROM forecast_inputs WHERE issue_time = (SELECT min(issue_time) FROM forecasts"
        " WHERE saved_at < issue_time + interval '14 hours') ORDER BY target_time",
    )
    assert after == inputs
    # The other days had no forecast, so they are calculated now.
    assert len(read_day(world, TODAY + timedelta(days=2))) == 24
    hours = hours_in_days(tomorrow, tomorrow + timedelta(days=1), world.config.timezone)
    run_comparison(world.config)
    with open_store("new_york", **world.config.database.model_dump()) as store:
        known = store.read_known_hours(hours[0], hours[-1] + pd.Timedelta(hours=1))
    assert [row["calculated_later"] for row in known] == [False] * 24 + [True] * 24


def test_without_forecasts_there_is_nothing_to_compare(
    make_world: MakeWorld, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO")
    world = make_world("zurich", TODAY)
    world.train_champion()

    run_comparison(world.config)

    assert "no forecasts" in caplog.text


def test_after_a_lost_competition_the_next_one_waits_a_week(make_world: MakeWorld) -> None:
    """Demand has changed, so the errors are high every day. No new model can pass this gate."""
    world = make_world("new_york", date(2026, 11, 5))
    impossible = world.config.gate.model_copy(update={"min_improvement": 0.99})
    world.config = world.config.model_copy(update={"gate": impossible})
    world.train_champion()
    run_backfill(world.config)
    run_comparison(world.config)
    assert needs_new_model(world.config)

    run_retraining(world.config)

    assert world.registry.find("challenger") is None
    answers = []
    for _ in range(8):
        answers.append(needs_new_model(world.config))
        world.now += timedelta(days=1)
    assert answers == [False] * 7 + [True]

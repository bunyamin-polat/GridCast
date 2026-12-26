"""Runs the monthly job from start to end, with a real model registry."""

from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from typing import Any

import pandas as pd
import pytest

from gridcast.adapters.registry import CHALLENGER, CHAMPION, SHADOW
from gridcast.config import Config
from gridcast.jobs.retraining import run_retraining, run_setup_challenge, run_shadow_training

BOTH_REGIONS = pytest.mark.parametrize("region", ["new_york", "zurich"])
MakeWorld = Callable[..., Any]


@BOTH_REGIONS
def test_a_new_model_wins_after_demand_has_changed_and_the_next_one_can_compete(
    make_world: MakeWorld, region: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO")
    world = make_world(region, date(2026, 11, 20))
    first = world.train_champion()

    run_retraining(world.config)

    second = world.registry.find(CHALLENGER)
    assert second not in (None, first)
    assert world.registry.find(CHAMPION) == first  # a person decides
    world.registry.promote()
    champion = world.registry.load(CHAMPION)
    # Yesterday in New York. Zurich publishes about a week later.
    late = world.config.features.safe_lag_hours // 24 - 1
    trained_until = world.now.date() - timedelta(days=late)
    assert champion.tags["trained_until"] == trained_until.isoformat()
    # Its own normal error, not the one of the first model.
    metrics = world.registry.metrics(champion.version)
    assert "test_mae_all" not in metrics
    assert metrics["validation_mae_all"] == pytest.approx(metrics["validation_mae_month_07"])
    assert metrics["recent_difference_high"] < 0  # better, and not only by luck

    # Weeks later. The tables from `make data` are now much older than the model in use.
    world.now = datetime.combine(date(2027, 1, 15), time(12), tzinfo=world.config.timezone)
    caplog.clear()
    run_retraining(world.config)

    assert "results on the newest weeks" in caplog.text
    assert "decision: " in caplog.text


@BOTH_REGIONS
def test_with_few_new_days_nothing_happens(
    make_world: MakeWorld, region: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO")
    world = make_world(region, date(2026, 10, 20))
    world.train_champion()

    run_retraining(world.config)

    assert world.registry.find(CHALLENGER) is None
    assert "decision: wait" in caplog.text


@BOTH_REGIONS
def test_a_changed_setup_competes_on_the_same_training_days(
    make_world: MakeWorld, region: str
) -> None:
    world = make_world(region, date(2026, 11, 5))
    world.change_day = date(2027, 1, 1)  # nothing changes in this period
    world.train_champion()

    run_setup_challenge(world.config)

    # The same setup on the same days is exactly as good, and that is enough.
    version = world.registry.find(CHALLENGER)
    assert version is not None
    challenger = world.registry.load(CHALLENGER)
    assert challenger.tags["trained_until"] == "2026-09-30"


@BOTH_REGIONS
def test_the_shadow_is_trained_on_the_same_days_as_the_model_in_use(
    make_world: MakeWorld, region: str
) -> None:
    world = make_world(region, date(2026, 11, 5))
    world.config = world.config.model_copy(
        update={"models": world.config.models.model_copy(update={"shadow": "xgboost"})}
    )
    champion = world.train_champion()

    run_shadow_training(world.config)

    assert world.registry.find(CHAMPION) == champion
    assert world.registry.find(CHALLENGER) is None
    assert world.registry.load(SHADOW).tags["trained_until"] == "2026-09-30"


@pytest.mark.parametrize("compete", [run_retraining, run_setup_challenge])
def test_an_older_model_competes_with_the_weather_it_was_trained_with(
    make_world: MakeWorld, compete: Callable[[Config], None]
) -> None:
    """With the weather of the new model, the older one would look much worse than it is."""
    world = make_world("new_york", date(2026, 11, 20), older_weather_is_colder_by=10)
    world.change_day = date(2027, 1, 1)
    world.train_champion(before_there_was_a_choice=True)

    compete(world.config)

    scores = pd.read_csv(world.config.reports / "retraining.csv")
    error = scores[scores["slice"] == "all"].set_index("model")["mae"]
    assert error["champion"] < 1.3 * error["challenger"]
    # The winner remembers its own weather.
    challenger = world.registry.find(CHALLENGER)
    if challenger is not None:
        assert world.registry.load(CHALLENGER).tags["weather"] == "newest"


def test_the_shadow_remembers_its_weather(make_world: MakeWorld) -> None:
    world = make_world("new_york", date(2026, 11, 5))
    world.config = world.config.model_copy(
        update={"models": world.config.models.model_copy(update={"shadow": "xgboost"})}
    )
    world.train_champion(before_there_was_a_choice=True)

    run_shadow_training(world.config)

    assert world.registry.load(SHADOW).tags["weather"] == "newest"

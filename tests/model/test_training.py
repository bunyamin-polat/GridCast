"""Runs the first training from start to end, with a real model registry."""

from collections.abc import Callable
from datetime import date
from typing import Any

import mlflow
import pandas as pd
import pytest

from gridcast.adapters.registry import CHALLENGER, CHAMPION
from gridcast.jobs.training import run_promotion, run_rollback, run_training, run_validation

MakeWorld = Callable[[str, date], Any]
TODAY = date(2026, 10, 20)


def test_a_good_model_is_registered_with_its_results(make_world: MakeWorld) -> None:
    world = make_world("zurich", TODAY)

    run_training(world.config)

    version = world.registry.find(CHALLENGER)
    metrics = world.registry.metrics(version)
    assert {"test_mae_all", "test_mae_month_08", "test_mae_month_09"} <= set(metrics)
    assert 0 < metrics["validation_range_coverage"] <= 1
    assert "validation_mae_all" not in metrics  # its test tells what error is normal
    assert world.registry.load(CHALLENGER).tags["trained_until"] == "2026-09-30"
    client = mlflow.MlflowClient(world.config.registry.tracking_uri)
    run = client.get_model_version(world.config.registry.model_name, version).run_id
    files = {file.path for file in client.list_artifacts(run)}
    assert files == {"base.yaml", "zurich.yaml", "test.csv", "raw_files.txt", "error_range.json"}


def test_a_model_that_fails_the_gate_is_never_registered(make_world: MakeWorld) -> None:
    world = make_world("zurich", TODAY)
    impossible = world.config.gate.model_copy(update={"min_improvement": 0.999})
    world.config = world.config.model_copy(update={"gate": impossible})

    with pytest.raises(SystemExit):
        run_training(world.config)

    assert world.registry.find(CHALLENGER) is None
    assert world.registry.find_newest_run({"region": "zurich", "gate": "failed"}) is not None


def test_promotion_and_rollback(make_world: MakeWorld) -> None:
    world = make_world("zurich", TODAY)
    first = world.train_champion()
    run_training(world.config)

    run_promotion(world.config)
    assert world.registry.find(CHAMPION) != first
    run_rollback(world.config)
    assert world.registry.find(CHAMPION) == first


def test_validation_compares_the_model_in_use_with_the_simple_forecast(
    make_world: MakeWorld,
) -> None:
    world = make_world("zurich", TODAY)

    run_validation(world.config)

    scores = pd.read_csv(world.config.reports / "backtest.csv")
    error = scores[scores["slice"] == "all"].set_index("model")["mae"]
    assert set(error.index) == {"naive", "xgboost"}
    assert error["xgboost"] < 0.5 * error["naive"]

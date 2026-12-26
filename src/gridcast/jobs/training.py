"""Compares, tunes and trains models, and decides which one is in use."""

import logging
import sys
from functools import partial

import pandas as pd

from gridcast.adapters.registry import Registry
from gridcast.adapters.source import code_version
from gridcast.config import Config
from gridcast.core.gate import Check
from gridcast.core.quality import fingerprint
from gridcast.training.backtest import TARGET, Block, feature_columns, make_blocks, run_backtest
from gridcast.training.baseline import SeasonalNaive
from gridcast.training.dataset import load_dataset, load_tables
from gridcast.training.evaluate import score_forecasts
from gridcast.training.final import (
    FinalResult,
    compare_with_operator,
    train_and_test,
    train_for_use,
)
from gridcast.training.models import model_from_config
from gridcast.training.tune import tune

logger = logging.getLogger(__name__)


def load_validation(config: Config) -> tuple[pd.DataFrame, list[Block]]:
    """Load the training and validation periods. The test period is not even loaded."""
    split = config.split
    dataset = load_dataset(config, split.train.start, split.validation.end)
    blocks = make_blocks(
        split.train.start,
        config.backtest.block_starts,
        split.validation.end,
        config.backtest.gap_hours,
        config.timezone,
    )
    return dataset, blocks


def run_validation(config: Config) -> None:
    """Compare the models on the validation period."""
    dataset, blocks = load_validation(config)
    forecasts = {"naive": run_backtest(SeasonalNaive, dataset, blocks)}
    for name in config.models.parameters:
        forecasts[name] = run_backtest(partial(model_from_config, config, name), dataset, blocks)
    scores = score_forecasts(
        dataset,
        forecasts,
        config.timezone,
        config.evaluation.peak_hours,
        config.evaluation.extreme_share,
    )
    config.reports.mkdir(parents=True, exist_ok=True)
    scores.to_csv(config.reports / "backtest.csv", index=False)
    logger.info("validation results\n%s", format_scores(scores))


def run_tuning(config: Config) -> None:
    """Search for better settings for each model on the validation period."""
    dataset, blocks = load_validation(config)
    config.reports.mkdir(parents=True, exist_ok=True)
    for name, space in config.tuning.space.items():
        results = tune(name, space, config.tuning.trials[name], dataset, blocks, config.models.seed)
        results.to_csv(config.reports / f"tuning_{name}.csv", index=False)
        logger.info("%s, best five\n%s", name, results.head(5).to_string(index=False))


def run_training(config: Config) -> None:
    """Train the chosen model, test it, run the quality gate and record everything in MLflow."""
    registry = Registry(config.registry)
    result = train_and_test(config)
    config.reports.mkdir(parents=True, exist_ok=True)
    report = config.reports / "test.csv"
    result.scores.to_csv(report, index=False)
    logger.info("test results\n%s", format_scores(result.scores))

    operator_file = config.interim / "operator_forecast.parquet"
    if operator_file.exists():
        comparison = compare_with_operator(
            result, pd.read_parquet(operator_file), config.models.final
        )
        logger.info("MAE next to the grid operator\n%s", comparison.round(0).to_string())

    model, checks = train_for_use(config)
    passed = report_checks([*result.checks, *checks])
    version = registry.record(
        parameters={"model": config.models.final, **config.models.parameters[config.models.final]},
        metrics={
            **name_metrics(result.scores, config.models.final, "test"),
            **monthly_errors(result, config),
        },
        tags={
            "region": config.region.key,
            "code": code_version(),
            "data": fingerprint(*load_tables(config)),
            "trained_until": config.split.test.end.isoformat(),
            "gate": "passed" if passed else "failed",
        },
        files=[report, *config.sources],
        model=model if passed else None,
        example=result.test[feature_columns(result.test)].dropna().head(5),
    )
    if not passed:
        logger.error("the model did not pass the quality gate")
        sys.exit(1)
    logger.info("model version %s passed the gate. Use `make promote` to put it in use", version)


def report_checks(checks: list[Check]) -> bool:
    """Log every check and return whether all of them passed."""
    for check in checks:
        logger.info("%s  %s (%s)", "PASS" if check.passed else "FAIL", check.name, check.detail)
    return all(check.passed for check in checks)


def name_metrics(scores: pd.DataFrame, model: str, period: str) -> dict[str, float]:
    """Turn the score table into names MLflow accepts, such as test_mae_peak_hours."""
    rows = scores[scores["model"] == model].set_index("slice")
    return {
        f"{period}_{metric}_{name.replace(' ', '_')}": float(rows.loc[name, metric])
        for metric in ("mae", "rmse", "mape", "p90")
        for name in rows.index
    }


def monthly_errors(result: FinalResult, config: Config) -> dict[str, float]:
    """Return the MAE of each month in the test, because errors differ between seasons."""
    month = result.test["time"].dt.tz_convert(config.timezone).dt.month
    error = (result.forecasts[config.models.final] - result.test[TARGET]).abs()
    monthly = error.groupby(month).mean()
    return {f"test_mae_month_{key:02d}": float(mae) for key, mae in monthly.items()}


def run_promotion(config: Config) -> None:
    """Put the challenger in use."""
    new, old = Registry(config.registry).promote()
    logger.info("model version %s is in use now, before it was %s", new, old or "none")


def run_rollback(config: Config) -> None:
    """Go back to the model that was in use before."""
    new, old = Registry(config.registry).roll_back()
    logger.info("model version %s is in use again instead of %s", new, old)


def format_scores(scores: pd.DataFrame) -> str:
    """Round the scores for reading."""
    table = scores.assign(mape=(scores["mape"] * 100).round(1))
    return table.round({"mae": 1, "rmse": 1, "p90": 1}).to_string(index=False)

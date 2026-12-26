"""Compares and trains models, and decides which one is in use."""

import logging
import sys
from functools import partial

import pandas as pd

from gridcast.adapters.registry import Registry
from gridcast.adapters.source import code_version
from gridcast.config import Config
from gridcast.core.gate import Check
from gridcast.core.quality import fingerprint
from gridcast.jobs.data import list_raw_files
from gridcast.training.backtest import TARGET, Block, make_blocks, run_backtest, select_inputs
from gridcast.training.baseline import SeasonalNaive
from gridcast.training.dataset import load_dataset, load_tables
from gridcast.training.evaluate import score_forecasts
from gridcast.training.final import compare_with_operator, train_and_test, train_for_use
from gridcast.training.models import model_from_config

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


def run_validation(config: Config, all_models: bool = False) -> None:
    """Check the model in use and the one in the background on the validation period."""
    dataset, blocks = load_validation(config)
    names = [name for name in (config.models.final, config.models.shadow) if name is not None]
    if all_models:
        names = list(config.models.parameters)
    forecasts = {"naive": run_backtest(SeasonalNaive, dataset, blocks)}
    for name in names:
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
            **monthly_errors(result.test, result.forecasts[config.models.final], "test", config),
        },
        tags={
            "region": config.region.key,
            "code": code_version(),
            "data": fingerprint(*load_tables(config)),
            "trained_until": config.split.test.end.isoformat(),
            "gate": "passed" if passed else "failed",
        },
        files=[report, *config.sources, list_raw_files(config)],
        model=model if passed else None,
        example=select_inputs(model, result.test).dropna().head(5),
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


def monthly_errors(
    dataset: pd.DataFrame, forecast: pd.Series, period: str, config: Config
) -> dict[str, float]:
    """Return the MAE of each month, because errors differ between seasons."""
    hours = dataset.loc[forecast.index]
    month = hours["time"].dt.tz_convert(config.timezone).dt.month
    monthly = (forecast - hours[TARGET]).abs().groupby(month).mean()
    return {f"{period}_mae_month_{key:02d}": float(mae) for key, mae in monthly.items()}


def validation_errors(config: Config) -> dict[str, float]:
    """Return the errors of the setup in use on the validation period.

    They tell how large the error normally is, for a model that never had a test of its own.
    """
    dataset, blocks = load_validation(config)
    forecast = run_backtest(lambda: model_from_config(config), dataset, blocks)
    error = float((forecast - dataset.loc[forecast.index, TARGET]).abs().mean())
    return {
        "validation_mae_all": error,
        **monthly_errors(dataset, forecast, "validation", config),
    }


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

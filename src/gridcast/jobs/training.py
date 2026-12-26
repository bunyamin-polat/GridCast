"""Compares and trains models, and decides which one is in use."""

import logging
import sys
from functools import partial
from pathlib import Path

import pandas as pd

from gridcast.adapters.registry import RANGE_FILE, WEATHER_TAG, Registry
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
from gridcast.training.ranges import COVERAGE, coverage, fit_range, predict_range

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
    # The normal errors of this model come from its test. The range needs more than one year.
    measured, range_file = measure_errors(config)
    in_range = {name: value for name, value in measured.items() if "range" in name}
    version = registry.record(
        parameters={"model": config.models.final, **config.models.parameters[config.models.final]},
        metrics={
            **name_metrics(result.scores, config.models.final, "test"),
            **monthly_errors(result.test, result.forecasts[config.models.final], "test", config),
            **in_range,
        },
        tags={
            "region": config.region.key,
            "code": code_version(),
            "data": fingerprint(*load_tables(config)),
            "trained_until": config.split.test.end.isoformat(),
            "gate": "passed" if passed else "failed",
            WEATHER_TAG: config.weather.forecasts,
        },
        files=[report, *config.sources, list_raw_files(config), range_file],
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


def measure_errors(config: Config) -> tuple[dict[str, float], Path]:
    """Find out how large the errors of the setup in use normally are.

    The model forecasts one block after the other, and never sees a block before it forecasts it.
    Returns its results on the validation period, and the file of a small model for the range
    around each forecast.
    """
    split, settings = config.split, config.backtest
    dataset = load_dataset(config, split.train.start, split.validation.end)
    # Without a temperature there is no forecast, so there is nothing to learn from these hours.
    dataset = dataset[dataset["temperature_c"].notna()]
    starts = (*settings.earlier_block_starts, *settings.block_starts)
    blocks = make_blocks(
        split.train.start, starts, split.validation.end, settings.gap_hours, config.timezone
    )
    forecast = run_backtest(lambda: model_from_config(config), dataset, blocks)

    day = dataset.loc[forecast.index, "time"].dt.tz_convert(config.timezone).dt.date
    earlier, newer = forecast[day < split.validation.start], forecast[day >= split.validation.start]
    hours = dataset.loc[newer.index]
    # Checked on hours that the range has not learned from. After that, it learns from all.
    limits = predict_range(fit_range(dataset, earlier, config.models.seed), hours, newer)
    results = {
        "validation_mae_all": float((newer - hours[TARGET]).abs().mean()),
        **monthly_errors(dataset, newer, "validation", config),
        "validation_range_coverage": coverage(hours[TARGET], limits),
        "validation_range_width": float((limits["high_mwh"] - limits["low_mwh"]).mean()),
    }
    config.reports.mkdir(parents=True, exist_ok=True)
    file = config.reports / RANGE_FILE
    fit_range(dataset, forecast, config.models.seed).save_model(file)
    logger.info(
        "the range around the forecast held %.0f%% of the real values on the validation period,"
        " %.0f%% are wanted. It is %.0f MWh wide on average",
        results["validation_range_coverage"] * 100,
        COVERAGE * 100,
        results["validation_range_width"],
    )
    return results, file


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

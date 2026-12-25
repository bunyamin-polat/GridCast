"""Commands to run GridCast from the terminal."""

import argparse
import logging
import sys
from functools import partial
from pathlib import Path

import httpx
import pandas as pd

from gridcast.adapters.eia import download_demand, read_demand, read_operator_forecast
from gridcast.adapters.weather import download_weather, read_weather
from gridcast.config import Config, load_config
from gridcast.core.calendar import hours_in_days
from gridcast.core.demand import clean_demand
from gridcast.core.weather import clean_weather
from gridcast.training.backtest import Block, make_blocks, run_backtest
from gridcast.training.dataset import load_dataset
from gridcast.training.evaluate import score_forecasts
from gridcast.training.final import compare_with_operator, train_and_test
from gridcast.training.models import make_model
from gridcast.training.tune import tune

logger = logging.getLogger(__name__)


def load_demand(client: httpx.Client, config: Config) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Download demand and clean it. Also return the grid operator's forecast."""
    settings = config.demand
    first, last = settings.period.start, settings.period.end
    paths = download_demand(client, config.paths.raw / "eia", first, last)
    operator = read_operator_forecast(paths, settings.region)
    plausible = settings.plausible_mwh
    known = operator["operator_mwh"].between(plausible.min, plausible.max)
    hours = hours_in_days(first, last, config.timezone)

    demand = clean_demand(
        read_demand(paths, settings.region),
        hours=hours,
        min_mwh=plausible.min,
        max_mwh=plausible.max,
        max_missing_share=settings.max_missing_share,
    )
    return demand, operator[known & operator["time"].isin(hours)]


def load_weather(client: httpx.Client, config: Config) -> pd.DataFrame:
    """Download and clean weather forecasts."""
    settings = config.weather
    hours = hours_in_days(settings.period.start, settings.period.end, config.timezone)
    path = download_weather(
        client,
        config.paths.raw / "weather",
        latitude=settings.latitude,
        longitude=settings.longitude,
        model=settings.model,
        # The last local day ends on the next UTC day.
        first=hours[0].date(),
        last=hours[-1].date(),
    )
    complete_from = hours_in_days(settings.complete_from, settings.complete_from, config.timezone)[
        0
    ]
    return clean_weather(read_weather(path), hours, complete_from, settings.max_missing_share)


def save_table(table: pd.DataFrame, name: str, config: Config) -> None:
    """Save a checked table and report its missing values."""
    config.paths.interim.mkdir(parents=True, exist_ok=True)
    output = config.paths.interim / f"{name}.parquet"
    table.to_parquet(output, index=False)

    logger.info("saved %d hours to %s", len(table), output)
    for column, count in table.isna().sum().items():
        if count > 0:
            logger.warning("%s: %d hours without a value", column, count)


def run_data(config: Config) -> None:
    """Download, check and save all source data."""
    # The sources can be slow, and a failed connection is worth a few more tries.
    transport = httpx.HTTPTransport(retries=3)
    with httpx.Client(transport=transport, timeout=60, follow_redirects=True) as client:
        demand, operator = load_demand(client, config)
        save_table(demand, "demand", config)
        save_table(operator, "operator_forecast", config)
        save_table(load_weather(client, config), "weather", config)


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
    models = {"naive": {}, **config.models.parameters}
    forecasts = {
        name: run_backtest(
            partial(make_model, name, parameters, config.models.seed), dataset, blocks
        )
        for name, parameters in models.items()
    }
    scores = score_forecasts(
        dataset,
        forecasts,
        config.timezone,
        config.evaluation.peak_hours,
        config.evaluation.extreme_share,
    )
    config.paths.reports.mkdir(parents=True, exist_ok=True)
    scores.to_csv(config.paths.reports / "backtest.csv", index=False)
    logger.info("validation results\n%s", format_scores(scores))


def run_tuning(config: Config) -> None:
    """Search for better settings for each model on the validation period."""
    dataset, blocks = load_validation(config)
    config.paths.reports.mkdir(parents=True, exist_ok=True)
    for name, space in config.tuning.space.items():
        results = tune(name, space, config.tuning.trials[name], dataset, blocks, config.models.seed)
        results.to_csv(config.paths.reports / f"tuning_{name}.csv", index=False)
        logger.info("%s, best five\n%s", name, results.head(5).to_string(index=False))


def run_training(config: Config) -> None:
    """Train the chosen model, check it on the test period and run the quality gate."""
    result = train_and_test(config)
    config.paths.reports.mkdir(parents=True, exist_ok=True)
    result.scores.to_csv(config.paths.reports / "test.csv", index=False)
    logger.info("test results\n%s", format_scores(result.scores))

    operator = pd.read_parquet(config.paths.interim / "operator_forecast.parquet")
    comparison = compare_with_operator(result, operator, config.models.final)
    logger.info("MAE next to the grid operator\n%s", comparison.round(0).to_string())

    for check in result.checks:
        logger.info("%s  %s (%s)", "PASS" if check.passed else "FAIL", check.name, check.detail)
    if not all(check.passed for check in result.checks):
        logger.error("the model did not pass the quality gate")
        sys.exit(1)
    logger.info("the model passed the quality gate")


def format_scores(scores: pd.DataFrame) -> str:
    """Round the scores for reading."""
    table = scores.assign(mape=(scores["mape"] * 100).round(1))
    return table.round({"mae": 0, "rmse": 0, "p90": 0}).to_string(index=False)


COMMANDS = {"data": run_data, "backtest": run_validation, "tune": run_tuning, "train": run_training}


def main() -> None:
    parser = argparse.ArgumentParser(prog="gridcast", description=__doc__)
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("--config", type=Path, default=Path("configs/base.yaml"))
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    COMMANDS[args.command](load_config(args.config))


if __name__ == "__main__":
    main()

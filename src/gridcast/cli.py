"""Commands to run GridCast from the terminal."""

import argparse
import logging
import sys
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path

import httpx
import pandas as pd

from gridcast.adapters.eia import download_demand, read_demand, read_operator_forecast
from gridcast.adapters.forecast_store import ForecastStore
from gridcast.adapters.registry import Registry
from gridcast.adapters.source import code_version
from gridcast.adapters.weather import download_weather, read_weather
from gridcast.config import Config, load_config
from gridcast.core.calendar import hours_in_days
from gridcast.core.demand import clean_demand, clean_recent_demand
from gridcast.core.gate import Check
from gridcast.core.quality import fingerprint
from gridcast.core.weather import clean_weather
from gridcast.inference.batch import forecast_day
from gridcast.training.backtest import Block, feature_columns, make_blocks, run_backtest
from gridcast.training.dataset import load_dataset
from gridcast.training.evaluate import score_forecasts
from gridcast.training.final import compare_with_operator, train_and_test, train_for_use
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


def open_client() -> httpx.Client:
    """The sources can be slow, and a failed connection is worth a few more tries."""
    transport = httpx.HTTPTransport(retries=3)
    return httpx.Client(transport=transport, timeout=60, follow_redirects=True)


def run_data(config: Config) -> None:
    """Download, check and save all source data."""
    with open_client() as client:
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
    """Train the chosen model, test it, run the quality gate and record everything in MLflow."""
    registry = Registry(config.registry)
    result = train_and_test(config)
    config.paths.reports.mkdir(parents=True, exist_ok=True)
    report = config.paths.reports / "test.csv"
    result.scores.to_csv(report, index=False)
    logger.info("test results\n%s", format_scores(result.scores))

    operator = pd.read_parquet(config.paths.interim / "operator_forecast.parquet")
    comparison = compare_with_operator(result, operator, config.models.final)
    logger.info("MAE next to the grid operator\n%s", comparison.round(0).to_string())

    model, checks = train_for_use(config)
    passed = report_checks([*result.checks, *checks])
    version = registry.record(
        parameters={"model": config.models.final, **config.models.parameters[config.models.final]},
        metrics=name_metrics(result.scores, config.models.final),
        tags={
            "code": code_version(),
            "data": fingerprint(
                pd.read_parquet(config.paths.interim / "demand.parquet"),
                pd.read_parquet(config.paths.interim / "weather.parquet"),
            ),
            "trained_until": config.split.test.end.isoformat(),
            "gate": "passed" if passed else "failed",
        },
        files=[report, config.source],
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


def name_metrics(scores: pd.DataFrame, model: str) -> dict[str, float]:
    """Turn the score table into names MLflow accepts, such as test_mae_peak_hours."""
    rows = scores[scores["model"] == model].set_index("slice")
    return {
        f"test_{metric}_{name.replace(' ', '_')}": float(rows.loc[name, metric])
        for metric in ("mae", "rmse", "mape", "p90")
        for name in rows.index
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
    return table.round({"mae": 0, "rmse": 0, "p90": 0}).to_string(index=False)


def run_forecast(config: Config) -> None:
    """Forecast tomorrow and store the result."""
    day = datetime.now(config.timezone).date() + timedelta(days=1)
    first = day - timedelta(days=config.forecast.history_days)
    registry = Registry(config.registry)

    with open_client() as client:
        paths = download_demand(client, config.paths.raw / "eia", first, day)
        demand = clean_recent_demand(
            read_demand(paths, config.demand.region),
            hours_in_days(first, day, config.timezone),
            config.demand.plausible_mwh.min,
            config.demand.plausible_mwh.max,
        )
        forecast = forecast_day(
            day,
            demand,
            load_weather=lambda: load_recent_weather(client, config, day),
            load_model=lambda: registry.load_champion(config.paths.models),
            config=config,
        )

    database = config.database
    with ForecastStore(database.host, database.port, database.name) as store:
        store.save(
            forecast.values,
            forecast.issue_time.to_pydatetime(),
            forecast.model_version,
            forecast.source,
        )
    local = forecast.values.tz_convert(config.timezone)
    logger.info(
        "forecast for %s from %s %s: %.0f to %.0f MWh, highest at %s",
        day,
        forecast.source,
        forecast.model_version,
        local.min(),
        local.max(),
        f"{local.idxmax():%H:%M}",
    )


def load_recent_weather(client: httpx.Client, config: Config, day: date) -> pd.DataFrame:
    """Download the weather forecast for one day and the day before it."""
    hours = hours_in_days(day - timedelta(days=1), day, config.timezone)
    settings = config.weather
    path = download_weather(
        client,
        config.paths.raw / "weather",
        latitude=settings.latitude,
        longitude=settings.longitude,
        model=settings.model,
        first=hours[0].date(),
        last=hours[-1].date(),
    )
    return clean_weather(read_weather(path), hours, hours[0], settings.max_missing_share)


COMMANDS = {
    "data": run_data,
    "backtest": run_validation,
    "tune": run_tuning,
    "train": run_training,
    "forecast": run_forecast,
    "promote": run_promotion,
    "rollback": run_rollback,
}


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

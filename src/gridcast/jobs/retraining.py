"""Decides whether new data calls for a new model, and trains one."""

import logging
from collections.abc import Mapping
from datetime import date, timedelta

import pandas as pd

from gridcast.adapters.registry import Registry
from gridcast.adapters.source import code_version
from gridcast.config import Config
from gridcast.core.quality import fingerprint
from gridcast.jobs.forecasting import first_fair_day, history_start, load_champion, today
from gridcast.jobs.sources import load_recent_demand, load_recent_weather, open_client
from gridcast.jobs.training import format_scores, name_metrics, report_checks
from gridcast.training.backtest import TARGET, feature_columns, fit, predict
from gridcast.training.challenge import compare_with_champion
from gridcast.training.dataset import load_tables, make_dataset
from gridcast.training.final import check_weather_response
from gridcast.training.models import make_model

logger = logging.getLogger(__name__)


def run_retraining(config: Config) -> None:
    """Check the model in use on new data. With enough new days, let a new model compete.

    A new model that wins becomes the challenger. A person decides whether it is used.
    """
    registry = Registry(config.registry)
    champion = load_champion(config)
    first = first_fair_day(champion)
    demand, weather = load_all_tables(config, first)
    last = last_complete_day(demand, config)
    days = (last - first).days + 1
    if days < 1:
        logger.info("there are no new days since the model in use was trained")
        return

    dataset = make_dataset(config, demand, weather, config.split.train.start, last)
    report_recent_error(dataset, champion.model, first, registry.metrics(champion.version), config)
    window = config.retraining.window_days
    if days < window:
        logger.info("decision: wait. %d new days, %d are needed to compare models", days, window)
        return

    challenge = compare_with_champion(dataset, champion.model, last, config)
    logger.info("results on the newest weeks\n%s", format_scores(challenge.scores))
    passed = report_checks(challenge.checks)
    if not passed:
        logger.info("decision: keep model version %s", champion.version)
        return

    name = config.models.final
    parameters = config.models.parameters[name]
    model = fit(make_model(name, parameters, config.models.seed), dataset)
    if not report_checks(check_weather_response(model, config)):
        logger.info("decision: keep model version %s", champion.version)
        return

    report = config.reports / "retraining.csv"
    report.parent.mkdir(parents=True, exist_ok=True)
    challenge.scores.to_csv(report, index=False)
    version = registry.record(
        parameters={"model": name, **parameters},
        metrics={
            **name_metrics(challenge.scores, "challenger", "recent"),
            # The setup is the same, so its test result stays the reference for later checks.
            **keep_test_errors(registry.metrics(champion.version)),
        },
        tags={
            "region": config.region.key,
            "code": code_version(),
            "data": fingerprint(demand, weather),
            "trained_until": last.isoformat(),
            "gate": "passed",
        },
        files=[report, *config.sources],
        model=model,
        example=dataset[feature_columns(dataset)].dropna().head(5),
    )
    logger.info(
        "decision: version %s is at least as good as the model in use. Look at the results, then "
        "use `make promote` to put it in use",
        version,
    )


def load_all_tables(config: Config, first_new_day: date) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Add the newest demand and weather to the tables from `make data`."""
    demand, weather = load_tables(config)
    now = today(config)
    with open_client() as client:
        start = history_start(config, first_new_day)
        new_demand, _ = load_recent_demand(client, config, start, now)
        new_weather = load_recent_weather(client, config, first_new_day, now)
    return _append(demand, new_demand), _append(weather, new_weather)


def _append(old: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    return pd.concat([old, new[new["time"] > old["time"].max()]], ignore_index=True)


def last_complete_day(demand: pd.DataFrame, config: Config) -> date:
    """Return the last local day whose final hour has a value."""
    newest = demand.loc[demand["demand_mwh"].notna(), "time"].max()
    # One hour after the newest hour is midnight when the day is complete.
    following = (newest + pd.Timedelta(hours=1)).tz_convert(config.timezone)
    return following.date() - timedelta(days=1)


def report_recent_error(
    dataset: pd.DataFrame,
    model: object,
    first: date,
    reference: Mapping[str, float],
    config: Config,
) -> None:
    """Log the error on the newest days, and warn when it is unusually high."""
    local_day = dataset["time"].dt.tz_convert(config.timezone).dt.date
    start = max(first, local_day.max() - timedelta(days=config.retraining.window_days - 1))
    recent = dataset[(local_day >= start) & dataset[TARGET].notna()]
    error = (predict(model, recent) - recent[TARGET]).abs().mean()
    naive = (predict(make_model("naive", {}, 0), recent) - recent[TARGET]).abs().mean()
    expected = expected_error(recent["time"].dt.tz_convert(config.timezone), reference)
    logger.info(
        "since %s: MAE %.0f, naive %.0f, expected from the test %.0f", start, error, naive, expected
    )
    if error > config.retraining.alert_ratio * expected or error > naive:
        logger.warning("the model in use is doing worse than expected")


def expected_error(local_time: pd.Series, reference: Mapping[str, float]) -> float:
    """Return the test error for the same months. Without them, use the whole test."""
    overall = reference["test_mae_all"]
    months = local_time.dt.month
    expected = [reference.get(f"test_mae_month_{month:02d}", overall) for month in months]
    return sum(expected) / len(expected)


def keep_test_errors(metrics: Mapping[str, float]) -> dict[str, float]:
    return {name: value for name, value in metrics.items() if name.startswith("test_mae")}

"""Decides whether new data calls for a new model, and trains one."""

import logging
from collections.abc import Mapping
from datetime import date, timedelta

import pandas as pd

from gridcast.adapters.forecast_store import open_store
from gridcast.adapters.registry import (
    CHALLENGER,
    CHAMPION,
    SHADOW,
    WEATHER_TAG,
    RegisteredModel,
    Registry,
)
from gridcast.adapters.source import code_version
from gridcast.config import Config
from gridcast.core.metrics import Difference
from gridcast.core.quality import fingerprint
from gridcast.jobs.data import list_raw_files
from gridcast.jobs.forecasting import (
    config_for,
    expected_errors,
    first_fair_day,
    load_champion,
    today,
)
from gridcast.jobs.sources import load_recent_demand, load_recent_weather, open_client
from gridcast.jobs.training import format_scores, measure_errors, name_metrics, report_checks
from gridcast.training.backtest import TARGET, Model, fit, predict, select_inputs
from gridcast.training.baseline import SeasonalNaive
from gridcast.training.challenge import Challenge, compare_setups, compare_with_champion
from gridcast.training.dataset import load_tables, load_weather_table, make_dataset
from gridcast.training.final import check_weather_response
from gridcast.training.models import model_from_config

logger = logging.getLogger(__name__)

# Two full weeks, so every weekday counts twice.
MIN_DAYS_FOR_SETUPS = 14

# The two kinds of competition, as they are written in MLflow.
NEW_DATA, NEW_SETUP = "new data", "new setup"


def run_retraining(config: Config) -> None:
    """Check the model in use on new data. With enough new days, let a new model compete.

    A new model that wins becomes the challenger. A person decides whether it is used.
    """
    registry = Registry(config.registry)
    champion = load_champion(config)
    first = first_fair_day(champion, config.features.safe_lag_hours)
    demand, weather = load_all_tables(config)
    last = last_complete_day(demand, config)
    days = (last - first).days + 1
    if days < 1:
        logger.info("there are no new days since the model in use was trained")
        return

    dataset = make_dataset(config, demand, weather, config.split.train.start, last)
    old_dataset = champion_dataset(champion, dataset, demand, last, config)
    report_recent_error(
        old_dataset, champion.model, first, registry.metrics(champion.version), config
    )
    window = config.retraining.window_days
    if days < window:
        logger.info("decision: wait. %d new days, %d are needed to compare models", days, window)
        return

    challenge = compare_with_champion(dataset, champion.model, last, config, old_dataset)
    logger.info("results on the newest weeks\n%s", format_scores(challenge.scores))
    report_difference(challenge.difference)
    model = None
    if report_checks(challenge.checks):
        model = fit(model_from_config(config), dataset)
        if not report_checks(check_weather_response(model, config)):
            model = None
    data = fingerprint(demand, weather)
    record_competition(NEW_DATA, config, champion, model, challenge, dataset, data, last)


def run_setup_challenge(config: Config) -> None:
    """Compare changed features or settings with the model in use, on days neither has seen.

    Both models are trained on the same period. If the new setup passes the quality gate and is
    at least as good, exactly the compared model becomes the challenger.
    """
    champion = load_champion(config)
    first = first_fair_day(champion, config.features.safe_lag_hours)
    trained_until = date.fromisoformat(champion.tags["trained_until"])
    demand, weather = load_all_tables(config)
    last = last_complete_day(demand, config)
    days = (last - first).days + 1
    if days < MIN_DAYS_FOR_SETUPS:
        logger.info("only %d new days, %d are needed", days, MIN_DAYS_FOR_SETUPS)
        return

    dataset = make_dataset(config, demand, weather, config.split.train.start, last)
    old_dataset = champion_dataset(champion, dataset, demand, last, config)
    model, challenge = compare_setups(
        dataset, champion.model, trained_until, first, config, old_dataset
    )
    logger.info("results from %s to %s\n%s", first, last, format_scores(challenge.scores))
    report_difference(challenge.difference)
    if not report_checks([*challenge.checks, *check_weather_response(model, config)]):
        model = None
    data = fingerprint(demand, weather)
    record_competition(NEW_SETUP, config, champion, model, challenge, dataset, data, trained_until)


def run_shadow_training(config: Config) -> None:
    """Train the model that runs in the background, on the same days as the model in use.

    It does not have to pass the quality gate, because nobody sees its forecasts.
    """
    name = config.models.shadow
    if name is None:
        logger.info("this region has no model for the background, see `shadow` in its settings")
        return
    champion = load_champion(config)
    trained_until = date.fromisoformat(champion.tags["trained_until"])
    demand, weather = load_all_tables(config)
    dataset = make_dataset(config, demand, weather, config.split.train.start, trained_until)
    model = fit(model_from_config(config, name), dataset)
    report_checks(check_weather_response(model, config))
    version = Registry(config.registry).record(
        parameters={"model": name, **config.models.parameters[name]},
        metrics={},
        tags={
            "region": config.region.key,
            "code": code_version(),
            "data": fingerprint(demand, weather),
            "trained_until": trained_until.isoformat(),
            "gate": "not needed, runs in the background",
            WEATHER_TAG: config.weather.forecasts,
        },
        files=[*config.sources, list_raw_files(config)],
        model=model,
        example=select_inputs(model, dataset).dropna().head(5),
        alias=SHADOW,
    )
    logger.info("version %s (%s) forecasts in the background from now on", version, name)


def record_competition(
    kind: str,
    config: Config,
    champion: RegisteredModel,
    model: Model | None,
    challenge: Challenge,
    dataset: pd.DataFrame,
    data: str,
    trained_until: date,
) -> None:
    """Store the results in MLflow, also when the new model has lost (`model` is None).

    A model that passed every check becomes the challenger.
    """
    report = config.reports / "retraining.csv"
    report.parent.mkdir(parents=True, exist_ok=True)
    challenge.scores.to_csv(report, index=False)
    name = config.models.final
    files = [report, *config.sources, list_raw_files(config)]
    normal_errors: dict[str, float] = {}
    if model is not None:
        normal_errors, range_file = measure_errors(config)
        files.append(range_file)
    version = Registry(config.registry).record(
        parameters={"model": name, **config.models.parameters[name]},
        metrics={
            **name_metrics(challenge.scores, "challenger", "recent"),
            "recent_difference": challenge.difference.mean,
            "recent_difference_low": challenge.difference.low,
            "recent_difference_high": challenge.difference.high,
            **normal_errors,
        },
        tags={
            "region": config.region.key,
            "code": code_version(),
            "data": data,
            "trained_until": trained_until.isoformat(),
            "gate": "failed" if model is None else "passed",
            WEATHER_TAG: config.weather.forecasts,
            "competition": kind,
            "competed_on": today(config).isoformat(),
        },
        files=files,
        model=model,
        example=None if model is None else select_inputs(model, dataset).dropna().head(5),
    )
    if version is None:
        logger.info("decision: keep model version %s", champion.version)
    else:
        logger.info(
            "decision: version %s is at least as good as the model in use. Look at the results,"
            " then use `make promote` to put it in use",
            version,
        )


def report_difference(difference: Difference) -> None:
    """Say whether the difference between both models is more than luck. The gate ignores this."""
    logger.info(
        "difference to the model in use: %+.1f MWh. On other days like these, it could be %+.1f to"
        " %+.1f%s",
        difference.mean,
        difference.low,
        difference.high,
        ": a tie, only more days can tell them apart" if difference.is_tie else "",
    )


def retrain_if_needed(config: Config) -> None:
    """Start a competition when the last weeks were bad. Runs every day after the comparison.

    This needs MLflow. The comparison before it does not, so this is also what fails, and sends an
    alert, when MLflow is down.
    """
    if needs_new_model(config):
        run_retraining(config)


def needs_new_model(config: Config) -> bool:
    """Tell whether the last weeks were so bad that a new model should compete right now.

    This is checked every day. Without it, the next chance is the first day of the next month.
    """
    registry = Registry(config.registry)
    if registry.find(CHALLENGER) is not None:
        return False  # a new model already waits for a decision
    if registry.find(CHAMPION) is None:
        return False  # there is no model yet that could have become worse
    champion = load_champion(config)
    first = first_fair_day(champion, config.features.safe_lag_hours)
    window = config.retraining.window_days
    with open_store(config.region.key, **config.database.model_dump()) as store:
        recent = store.read_recent_errors(first, window)
    if recent["days"] < window:
        return False
    expected, error = recent["expected_error"], recent["model_error"]
    is_high = expected is not None and error > config.retraining.alert_ratio * expected
    if not is_high and error <= recent["naive_error"]:
        return False
    newest = registry.find_newest_run({"region": config.region.key, "competition": NEW_DATA})
    if newest is not None:
        next_day = date.fromisoformat(newest["competed_on"]) + timedelta(
            days=config.retraining.wait_days
        )
        if today(config) < next_day:
            logger.info("the error is still high. The next competition can start on %s", next_day)
            return False
    logger.warning(
        "the error of the last %d days is %.1f, expected were %s. A new model competes now",
        window,
        error,
        "unknown" if expected is None else f"{expected:.1f}",
    )
    return True


def load_all_tables(config: Config) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Add the newest demand and weather to the tables from `make data`.

    The new part starts where the saved tables end, so there is never a gap between them.
    """
    demand, weather = load_tables(config)
    with open_client() as client:
        new_demand, _ = load_recent_demand(client, config, _last_day(demand, config), today(config))
    return _append(demand, new_demand), _add_newest_weather(weather, config)


def champion_dataset(
    champion: RegisteredModel,
    dataset: pd.DataFrame,
    demand: pd.DataFrame,
    last: date,
    config: Config,
) -> pd.DataFrame:
    """Return the same hours as `dataset`, with the weather the model in use was trained with.

    With other weather than in its training, it would look worse than it is.
    """
    own = config_for(champion, config)
    if own.weather == config.weather:
        return dataset
    weather = _add_newest_weather(load_weather_table(own), own)
    return make_dataset(own, demand, weather, config.split.train.start, last)


def _add_newest_weather(weather: pd.DataFrame, config: Config) -> pd.DataFrame:
    with open_client() as client:
        new = load_recent_weather(client, config, _last_day(weather, config), today(config))
    return _append(weather, new)


def _last_day(table: pd.DataFrame, config: Config) -> date:
    return table["time"].max().tz_convert(config.timezone).date()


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
    naive = (predict(SeasonalNaive(), recent) - recent[TARGET]).abs().mean()
    local = pd.DatetimeIndex(recent["time"]).tz_convert(config.timezone)
    expected = sum(expected_errors(local, reference)) / len(local)
    logger.info("since %s: MAE %.1f, naive %.1f, expected %.1f", start, error, naive, expected)
    if error > config.retraining.alert_ratio * expected or error > naive:
        logger.warning("the model in use is doing worse than expected")

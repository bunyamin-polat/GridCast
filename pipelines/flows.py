"""Runs the GridCast jobs on a schedule with Prefect.

Prefect starts each job on time, tries again when it fails and keeps the logs. The jobs
themselves do not know about Prefect, so they also run from the command line.
"""

import logging
import os

# Show the log messages of our own code in Prefect. Must be set before Prefect is imported.
os.environ.setdefault("PREFECT_LOGGING_EXTRA_LOGGERS", "gridcast")

from prefect import Flow, flow, serve
from prefect.deployments.runner import RunnerDeployment
from prefect.schedules import Cron

from gridcast.config import Config, load_all_configs, load_config
from gridcast.jobs.forecasting import forecast_if_missing, run_comparison, run_forecast
from gridcast.jobs.retraining import retrain_if_needed, run_retraining
from gridcast.logs import make_handler, run_job

# Prefect replaces the normal log settings, so our own messages get their own output for Loki.
_logger = logging.getLogger("gridcast")
_logger.setLevel(logging.INFO)
_logger.addHandler(make_handler())


# When every source is slow and is asked three times, this can take more than 15 minutes.
@flow(name="forecast", retries=2, retry_delay_seconds=60, timeout_seconds=1200)
def forecast_flow(region: str) -> None:
    """Forecast tomorrow. If the model cannot run, the job itself uses last week's demand."""
    run_job("forecast", run_forecast, load_config(region))


# Prefect can forget a job that was planned while the computer was off. This one comes every hour,
# so it also helps after a restart or a long problem of a source.
@flow(name="catch-up", timeout_seconds=1200)
def catch_up_flow(region: str) -> None:
    """Forecast tomorrow when that has not happened yet."""
    run_job("catch-up", forecast_if_missing, load_config(region))


# As long as the retraining, because it can start one.
@flow(name="compare", retries=2, retry_delay_seconds=300, timeout_seconds=1800)
def compare_flow(region: str) -> None:
    """Compare stored forecasts with actual demand. Bad weeks start a new competition."""
    config = load_config(region)
    run_job("compare", run_comparison, config)
    run_job("retrain", retrain_if_needed, config)


@flow(name="retrain", retries=1, retry_delay_seconds=600, timeout_seconds=1800)
def retrain_flow(region: str) -> None:
    """Let a new model compete. It never puts a model in use, a person does that."""
    run_job("retrain", run_retraining, load_config(region))


def plan(job: Flow, cron: str, config: Config) -> RunnerDeployment:
    """Schedule a job for one region, in the local time of that region."""
    return job.to_deployment(
        config.region.key,
        parameters={"region": config.region.key},
        schedule=Cron(cron, timezone=config.timezone.key),
    )


def plan_all() -> list[RunnerDeployment]:
    """Schedule every job for every region."""
    return [
        plan(job, cron, config)
        for config in load_all_configs().values()
        for job, cron in (
            (forecast_flow, config.schedule.forecast),
            (catch_up_flow, config.schedule.catch_up),
            (compare_flow, config.schedule.compare),
            (retrain_flow, config.schedule.retrain),
        )
    ]


if __name__ == "__main__":
    serve(*plan_all())

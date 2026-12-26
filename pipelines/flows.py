"""Runs the GridCast jobs on a schedule with Prefect.

Prefect starts each job on time, tries again when it fails and keeps the logs. The jobs
themselves do not know about Prefect, so they also run from the command line.
"""

import logging
import os

# Show the log messages of our own code in Prefect. Must be set before Prefect is imported.
os.environ.setdefault("PREFECT_LOGGING_EXTRA_LOGGERS", "gridcast")

from prefect import Flow, flow, serve
from prefect.schedules import Cron

from gridcast.config import Config, load_all_configs, load_config
from gridcast.jobs.forecasting import run_comparison, run_forecast
from gridcast.jobs.retraining import needs_new_model, run_retraining
from gridcast.logs import make_handler, run_job

# Prefect replaces the normal log settings, so our own messages get their own output for Loki.
_logger = logging.getLogger("gridcast")
_logger.setLevel(logging.INFO)
_logger.addHandler(make_handler())


@flow(name="forecast", retries=2, retry_delay_seconds=60, timeout_seconds=600)
def forecast_flow(region: str) -> None:
    """Forecast tomorrow. If the model cannot run, the job itself uses last week's demand."""
    run_job("forecast", run_forecast, load_config(region))


# As long as the retraining, because it can start one.
@flow(name="compare", retries=2, retry_delay_seconds=300, timeout_seconds=1800)
def compare_flow(region: str) -> None:
    """Compare stored forecasts with actual demand. Bad weeks start a new competition."""
    config = load_config(region)
    run_job("compare", run_comparison, config)
    if needs_new_model(config):
        run_job("retrain", run_retraining, config)


@flow(name="retrain", retries=1, retry_delay_seconds=600, timeout_seconds=1800)
def retrain_flow(region: str) -> None:
    """Let a new model compete. It never puts a model in use, a person does that."""
    run_job("retrain", run_retraining, load_config(region))


def plan(job: Flow, cron: str, config: Config) -> object:
    """Schedule a job for one region, in the local time of that region."""
    return job.to_deployment(
        config.region.key,
        parameters={"region": config.region.key},
        schedule=Cron(cron, timezone=config.timezone.key),
    )


if __name__ == "__main__":
    deployments = []
    for config in load_all_configs().values():
        deployments += [
            plan(forecast_flow, config.schedule.forecast, config),
            plan(compare_flow, config.schedule.compare, config),
            plan(retrain_flow, config.schedule.retrain, config),
        ]
    serve(*deployments)

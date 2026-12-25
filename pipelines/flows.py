"""Runs the GridCast jobs on a schedule with Prefect.

Prefect starts each job on time, tries again when it fails and keeps the logs. The jobs
themselves do not know about Prefect, so they also run from the command line.
"""

import logging
import os
from pathlib import Path

# Show the log messages of our own code in Prefect. Must be set before Prefect is imported.
os.environ.setdefault("PREFECT_LOGGING_EXTRA_LOGGERS", "gridcast")

from prefect import flow, serve
from prefect.schedules import Cron

from gridcast.config import load_config
from gridcast.jobs.forecasting import run_comparison, run_forecast
from gridcast.jobs.retraining import run_retraining

logging.getLogger("gridcast").setLevel(logging.INFO)

CONFIG = load_config(Path("configs/base.yaml"))


@flow(name="forecast", retries=2, retry_delay_seconds=60, timeout_seconds=600)
def forecast_flow() -> None:
    """Forecast tomorrow. If the model cannot run, the job itself uses last week's demand."""
    run_forecast(CONFIG)


@flow(name="compare", retries=2, retry_delay_seconds=300, timeout_seconds=600)
def compare_flow() -> None:
    """Compare stored forecasts with actual demand."""
    run_comparison(CONFIG)


@flow(name="retrain", retries=1, retry_delay_seconds=600, timeout_seconds=1800)
def retrain_flow() -> None:
    """Let a new model compete. It never puts a model in use, a person does that."""
    run_retraining(CONFIG)


def at(cron: str) -> Cron:
    """Schedules follow New York time, also when the clocks change."""
    return Cron(cron, timezone=CONFIG.timezone.key)


if __name__ == "__main__":
    serve(
        forecast_flow.to_deployment("daily", schedule=at(CONFIG.schedule.forecast)),
        compare_flow.to_deployment("daily", schedule=at(CONFIG.schedule.compare)),
        retrain_flow.to_deployment("monthly", schedule=at(CONFIG.schedule.retrain)),
    )

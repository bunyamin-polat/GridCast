"""Searches for better settings of one model, with several trials at the same time.

Ray gives every trial its own processor cores and starts the next one when some are free. The same
file runs on your own computer (`make search`) and in the cluster (`make cluster-search`).

It only shows the results. A person decides whether to change the settings in configs/.
"""

import argparse
import logging
import os
import time

# Ray must not send usage numbers, and must not copy the whole project for every trial.
os.environ.setdefault("RAY_USAGE_STATS_ENABLED", "0")
os.environ.setdefault("RAY_ENABLE_UV_RUN_RUNTIME_ENV", "0")

import pandas as pd
import ray

from gridcast.config import Config, load_config
from gridcast.jobs.training import load_validation
from gridcast.logs import configure_logging
from gridcast.training.backtest import Block
from gridcast.training.tune import sample_settings, score_settings

logger = logging.getLogger("gridcast.search")


@ray.remote
def try_settings(
    config: Config,
    model: str,
    data: tuple[pd.DataFrame, list[Block]],
    settings: dict[str, float | int],
    cores: int,
) -> tuple[dict[str, float | int], float, float]:
    """Return the settings, their error on the validation period, and the seconds it took."""
    started = time.monotonic()
    error = score_settings(config, model, {**settings, "n_jobs": cores}, *data)
    return settings, error, time.monotonic() - started


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", default="new_york")
    parser.add_argument("--model", help="another model than the one in the settings")
    parser.add_argument("--trials", type=int, help="how many settings to try, besides the current")
    parser.add_argument("--cores", type=int, default=2, help="processor cores for each trial")
    arguments = parser.parse_args()

    configure_logging()
    config = load_config(arguments.region)
    if config.search is None:
        parser.error(f"{arguments.region} has no `search` in its settings")

    model = arguments.model or config.search.model
    data = load_validation(config)
    # The settings in use come first, so there is always something to compare with.
    current = {name: config.models.parameters[model][name] for name in config.search.space}
    trials = arguments.trials or config.search.trials
    candidates = [current, *sample_settings(config.search.space, trials, config.models.seed)]

    started = time.monotonic()
    ray.init(log_to_driver=False, logging_level=logging.WARNING)
    logger.info(
        "%s: %d trials on %d cores, %d for each trial",
        model,
        len(candidates),
        ray.cluster_resources()["CPU"],
        arguments.cores,
    )
    shared = ray.put(data)  # one copy for all trials on the same computer
    task = try_settings.options(num_cpus=arguments.cores)
    waiting = [
        task.remote(config, model, shared, settings, arguments.cores) for settings in candidates
    ]
    results = []
    while waiting:
        [done], waiting = ray.wait(waiting)
        settings, error, seconds = ray.get(done)
        results.append(
            {"error": error, "current": settings == current, "seconds": seconds} | settings
        )
        logger.info(
            "%2d of %d: error %.1f after %.0f s", len(results), len(candidates), error, seconds
        )
    took = time.monotonic() - started

    table = pd.DataFrame(results).sort_values("error", ignore_index=True)
    logger.info("best first\n%s", table.round({"error": 1, "seconds": 0}).to_string(index=False))
    logger.info("%.0f s in total", took)


if __name__ == "__main__":
    main()

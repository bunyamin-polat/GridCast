"""Commands to run GridCast from the terminal."""

import argparse
from functools import partial

from gridcast.config import list_regions, load_config
from gridcast.jobs import data, forecasting, retraining, training
from gridcast.logs import configure_logging, run_job

COMMANDS = {
    "data": data.run_data,
    "tables": data.run_tables,
    "backtest": training.run_validation,
    "backtest-all": partial(training.run_validation, all_models=True),
    "train": training.run_training,
    "forecast": forecasting.run_forecast,
    "backfill": forecasting.run_backfill,
    "compare": forecasting.run_comparison,
    "retrain": retraining.run_retraining,
    "challenge": retraining.run_setup_challenge,
    "shadow": retraining.run_shadow_training,
    "promote": training.run_promotion,
    "rollback": training.run_rollback,
}


def main() -> None:
    """Run one command for one region, for example `forecast --region zurich`."""
    parser = argparse.ArgumentParser(prog="gridcast", description=__doc__)
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("--region", choices=list_regions(), default="new_york")
    args = parser.parse_args()

    configure_logging()
    run_job(args.command, COMMANDS[args.command], load_config(args.region))


if __name__ == "__main__":
    main()

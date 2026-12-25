"""Commands to run GridCast from the terminal."""

import argparse
import logging

from gridcast.config import list_regions, load_config
from gridcast.jobs import data, forecasting, retraining, training

COMMANDS = {
    "data": data.run_data,
    "backtest": training.run_validation,
    "tune": training.run_tuning,
    "train": training.run_training,
    "forecast": forecasting.run_forecast,
    "backfill": forecasting.run_backfill,
    "compare": forecasting.run_comparison,
    "retrain": retraining.run_retraining,
    "challenge": retraining.run_setup_challenge,
    "promote": training.run_promotion,
    "rollback": training.run_rollback,
}


def main() -> None:
    parser = argparse.ArgumentParser(prog="gridcast", description=__doc__)
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("--region", choices=list_regions(), default="new_york")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    COMMANDS[args.command](load_config(args.region))


if __name__ == "__main__":
    main()

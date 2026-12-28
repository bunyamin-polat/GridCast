"""Tells Docker whether the scheduler works. It only passes when Prefect knows every job and has
heard from the scheduler a moment ago.

It uses nothing but Python itself, because it runs every few seconds.
"""

import json
import os
import sys
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

JOBS = ("forecast", "catch-up", "compare", "retrain")
# The scheduler asks Prefect for work every 10 seconds.
SILENT_FOR = timedelta(seconds=30)


def find_problem(planned: list[dict[str, str]], regions: int, now: datetime) -> str | None:
    """Return what is wrong with the jobs that Prefect knows, or None."""
    awake = [
        job
        for job in planned
        if job["last_polled"] and now - datetime.fromisoformat(job["last_polled"]) < SILENT_FOR
    ]
    wanted = regions * len(JOBS)
    return None if len(awake) == wanted else f"{len(awake)} of {wanted} jobs are waiting for work"


def main() -> None:
    request = urllib.request.Request(
        f"{os.environ['PREFECT_API_URL']}/deployments/filter",
        data=b"{}",
        headers={"content-type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=5) as answer:
        planned = json.load(answer)
    regions = len(list(Path("configs/regions").glob("*.yaml")))
    sys.exit(find_problem(planned, regions, datetime.now(UTC)))


if __name__ == "__main__":
    main()

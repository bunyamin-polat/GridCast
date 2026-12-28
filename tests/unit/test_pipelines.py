"""The scheduler runs in its own container, so nothing else would notice when it cannot start."""

import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from gridcast.config import list_regions

PIPELINES = Path("pipelines")
NOW = datetime(2026, 12, 27, 9, tzinfo=UTC)


def test_every_region_gets_every_job_in_its_own_time() -> None:
    # In its own process, because Prefect changes the log settings of the whole program.
    code = (
        "from flows import plan_all\n"
        "for one in plan_all():\n"
        "    plan = one.schedules[0].schedule\n"
        "    print(one.flow_name, one.name, one.parameters['region'], plan.cron, plan.timezone)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        env={"PYTHONPATH": str(PIPELINES)},
        capture_output=True,
        text=True,
        check=True,
    )

    lines = result.stdout.splitlines()
    assert len(lines) == 4 * len(list_regions())
    assert "forecast new_york new_york 0 10 * * * America/New_York" in lines
    assert "retrain zurich zurich 0 12 1 * * Europe/Zurich" in lines
    assert "catch-up zurich zurich 5 11-23 * * * Europe/Zurich" in lines


@pytest.mark.parametrize(
    ("jobs", "seconds_ago", "problem"),
    [
        (8, 9, None),
        (8, 45, "0 of 8 jobs are waiting for work"),  # the scheduler stopped
        (7, 9, "7 of 8 jobs are waiting for work"),
        (0, 0, "0 of 8 jobs are waiting for work"),
    ],
)
def test_the_scheduler_is_healthy_only_while_it_asks_for_work(
    monkeypatch: pytest.MonkeyPatch, jobs: int, seconds_ago: int, problem: str | None
) -> None:
    monkeypatch.syspath_prepend(PIPELINES)
    from check import find_problem

    asked = (NOW - timedelta(seconds=seconds_ago)).isoformat()

    assert find_problem([{"last_polled": asked}] * jobs, regions=2, now=NOW) == problem
    assert find_problem([{"last_polled": None}] * 8, regions=2, now=NOW) is not None


def test_the_health_check_knows_every_job() -> None:
    """Both files name the jobs, because the health check uses nothing but Python itself."""
    code = (
        "from check import JOBS\n"
        "from flows import plan_all\n"
        "assert {one.flow_name for one in plan_all()} == set(JOBS)"
    )
    subprocess.run([sys.executable, "-c", code], env={"PYTHONPATH": str(PIPELINES)}, check=True)

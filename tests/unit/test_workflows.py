"""The job that publishes the image runs only after a merge, so a pull request cannot test it."""

from pathlib import Path

import pytest
import yaml

WORKFLOWS = sorted(Path(".github/workflows").glob("*.yml"))
# These build the views with dbt, which needs uv.
NEEDS_UV = ("make up", "make start", "make views")


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.stem)
def test_every_job_that_starts_the_services_installs_uv(path: Path) -> None:
    jobs = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]
    for name, job in jobs.items():
        steps = job.get("steps", [])
        first = [i for i, step in enumerate(steps) if step.get("run", "").startswith(NEEDS_UV)]
        uv = [i for i, step in enumerate(steps) if "setup-uv" in step.get("uses", "")]
        assert not first or (uv and uv[0] < first[0]), f"{name} has no uv"

"""Mistakes in the workflows show up late, or not at all: some jobs only run after a merge, and a
check that was left out by mistake looks like a passed one."""

import runpy
import subprocess
import sys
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


find_needed = runpy.run_path(".github/needed.py")["find_needed"]
EVERYTHING = {"integration", "web", "cloud", "image", "cluster"}


@pytest.mark.parametrize(
    ("files", "needed"),
    [
        (["README.md", "docs/images/tools/aws.svg", "notebooks/01_eda.ipynb"], set()),
        (["web/src/App.tsx"], {"web", "image"}),
        (["pipelines/flows.py", "src/gridcast/adapters/weather.py"], {"integration", "image"}),
        (["tests/unit/test_api.py"], {"integration"}),
        (["src/gridcast/serving/app.py"], {"integration", "image", "cluster"}),
        (["deploy/kubernetes/api/service.yaml"], {"image", "cluster"}),
        (["deploy/aws/main.tf"], {"cloud"}),
        (["uv.lock"], {"integration", "image", "cluster"}),
        # One file is enough.
        (["README.md", "deploy/backup/restore.sh"], {"image"}),
        # Not on any list, or not known: better too much than too little.
        (["Makefile"], EVERYTHING),
        ([".github/workflows/ci.yml"], EVERYTHING),
        (["a-new-folder/file.py"], EVERYTHING),
        ([], EVERYTHING),
    ],
    ids=lambda value: value[0] if isinstance(value, list) and value else None,
)
def test_only_the_checks_that_the_files_can_change_are_needed(
    files: list[str], needed: set[str]
) -> None:
    assert {check for check, is_needed in find_needed(files).items() if is_needed} == needed


def test_a_check_is_only_left_out_when_the_answer_is_a_clear_no() -> None:
    """Without an answer, for example after an error, everything runs."""
    jobs = yaml.safe_load(Path(".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]
    assert set(jobs) == {"changes", "check"} | EVERYTHING - {"cluster"}
    assert set(jobs["changes"]["outputs"]) == EVERYTHING
    assert "if" not in jobs["check"]  # lint, the fast tests and the website always run
    for name in EVERYTHING - {"cluster"}:
        assert jobs[name]["needs"] == "changes"
        assert "!cancelled()" in jobs[name]["if"]
        assert f"needs.changes.outputs.{name} != 'false'" in jobs[name]["if"]
    parts = [step["if"] for step in jobs["image"]["steps"] if "if" in step]
    assert parts.count("needs.changes.outputs.cluster != 'false'") == 2


def test_the_api_does_not_load_the_code_that_kubernetes_does_not_test() -> None:
    code = "import sys, gridcast.serving.main; print(*sys.modules)"
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    loaded = [
        f"src/{name.replace('.', '/')}"
        for name in result.stdout.split()
        if name.startswith("gridcast.")
    ]

    assert "src/gridcast/serving/app" in loaded
    for module in loaded:
        assert find_needed([f"{module}.py"])["cluster"], module


def test_the_published_image_was_tested_on_both_processors() -> None:
    """A job that only builds for ARM would publish something that never ran."""
    jobs = yaml.safe_load(Path(".github/workflows/cd.yml").read_text(encoding="utf-8"))["jobs"]
    computers = jobs["publish"]["strategy"]["matrix"]["include"]
    commands = [step.get("run", "") for step in jobs["publish"]["steps"]]
    [combine] = [step["run"] for step in jobs["combine"]["steps"]]

    assert {one["processor"] for one in computers} == {"amd64", "arm64"}
    assert jobs["publish"]["runs-on"] == "${{ matrix.computer }}"
    pushed = next(i for i, command in enumerate(commands) if "docker push" in command)
    assert commands.index("make start") < commands.index("make smoke-test") < pushed
    assert jobs["combine"]["needs"] == "publish"
    for one in computers:
        assert f'"$IMAGE:$GITHUB_SHA-{one["processor"]}"' in combine

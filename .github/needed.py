"""Decides which checks a pull request needs. It reads the names of the changed files.

Each check has a list of files that cannot change its result. A check is left out only when every
changed file is on its list. So a new kind of file always starts everything, until somebody writes
it down here. Every Monday, everything runs anyway.
"""

import sys

TEXTS = ("docs/", "notebooks/", "mkdocs.yml", "README.md", "LICENSE")
PYTHON = ("src/", "pipelines/", "dbt/", "configs/", "tests/", "pyproject.toml", "uv.lock")
# Code that only the scheduled jobs use. The API does not load it.
JOBS = (
    "pipelines/",
    "dbt/",
    "src/gridcast/cli.py",
    "src/gridcast/inference/",
    "src/gridcast/jobs/",
    *(f"src/gridcast/adapters/{name}.py" for name in ("download", "ewz", "nyiso", "weather")),
)
NOT_KUBERNETES = ("deploy/aws/", "deploy/backup/", "deploy/compose/", "deploy/drill/")

NO_INFLUENCE = {
    "integration": (*TEXTS, "web/", "deploy/"),
    "web": (*TEXTS, *PYTHON, "deploy/"),
    "cloud": (*TEXTS, *PYTHON, "web/", "deploy/kubernetes/", *NOT_KUBERNETES[1:]),
    "image": (*TEXTS, "tests/", "deploy/aws/"),
    # A part of the check "image": the same image in Kubernetes.
    "cluster": (*TEXTS, *JOBS, *NOT_KUBERNETES, "tests/", "web/"),
}


def find_needed(files: list[str]) -> dict[str, bool]:
    """Say for each check whether it must run. Without any names, everything must."""
    return {
        check: not files or not all(file.startswith(harmless) for file in files)
        for check, harmless in NO_INFLUENCE.items()
    }


if __name__ == "__main__":
    for check, needed in find_needed(sys.stdin.read().splitlines()).items():
        sys.stdout.write(f"{check}={str(needed).lower()}\n")

"""Finds out which code version is running."""

import os
import subprocess


def code_version() -> str:
    """Return the git commit. "-changed" means there were edits that are not committed.

    A Docker image has no git, so there it comes from CODE_VERSION.
    """
    built_from = os.environ.get("CODE_VERSION")
    if built_from:
        return built_from
    commit = _git("rev-parse", "HEAD")
    changed = _git("status", "--porcelain", "--untracked-files=no")
    return f"{commit}-changed" if changed else commit


def _git(*arguments: str) -> str:
    result = subprocess.run(["git", *arguments], capture_output=True, text=True, check=True)
    return result.stdout.strip()

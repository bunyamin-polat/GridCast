"""Saves raw files as versions that never change."""

import hashlib
from datetime import datetime
from pathlib import Path


def save_version(content: bytes, folder: Path, suffix: str, now: datetime) -> Path:
    """Save the content as a new version, unless the newest version is already the same.

    The file name holds the download time and the start of the sha256 hash.
    """
    digest = hashlib.sha256(content).hexdigest()[:12]
    versions = sorted(folder.glob(f"*{suffix}"))
    if versions and versions[-1].name.endswith(f"{digest}{suffix}"):
        return versions[-1]

    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{now:%Y%m%dT%H%M%SZ}_{digest}{suffix}"
    # Write to a temporary file first, so a crash never leaves half a version behind.
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_bytes(content)
    temporary.rename(path)
    return path

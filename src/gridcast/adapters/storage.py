"""Saves raw files as versions that never change."""

import gzip
import hashlib
from datetime import datetime
from pathlib import Path


def newest_versions(folder: Path) -> list[str]:
    """Return the newest file in each folder below this one. These are the files we work with."""
    newest = {path.parent: path for path in sorted(folder.rglob("*Z_*")) if path.suffix != ".tmp"}
    return sorted(str(path) for path in newest.values())


def save_version(content: bytes, folder: Path, suffix: str, now: datetime) -> Path:
    """Save the content as a new version, unless the newest version is already the same.

    The file name holds the download time and the start of the sha256 hash of the content. With a
    suffix that ends in .gz, the file is saved compressed.
    """
    digest = hashlib.sha256(content).hexdigest()[:12]
    versions = sorted(folder.glob(f"*{suffix}"))
    if versions and versions[-1].name.endswith(f"{digest}{suffix}"):
        return versions[-1]

    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{now:%Y%m%dT%H%M%SZ}_{digest}{suffix}"
    # Write to a temporary file first, so a crash never leaves half a version behind.
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_bytes(gzip.compress(content) if suffix.endswith(".gz") else content)
    temporary.rename(path)
    return path

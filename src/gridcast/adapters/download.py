"""Downloads files from sources that sometimes fail or stop halfway."""

import logging
import time
from collections.abc import Callable, Mapping
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

ATTEMPTS = 3
WAIT_SECONDS = 10.0
# Some sources count our requests per minute. After too many, we wait for the next minute.
SLOW_DOWN_SECONDS = 60.0


class IncompleteDownloadError(httpx.HTTPError):
    """The source answered, but a part of the file is missing."""


def fetch(
    client: httpx.Client,
    url: str,
    is_complete: Callable[[bytes], bool],
    params: Mapping[str, str | float] | None = None,
) -> bytes:
    """Download one file. Try again when the source fails or sends only a part of the file."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            response = client.get(url, params=params)
            response.raise_for_status()
            if not is_complete(response.content):
                raise IncompleteDownloadError(f"{url} was not sent completely")
            return response.content
        except httpx.HTTPError as error:
            if attempt == ATTEMPTS:
                raise
            logger.warning("download %d of %d failed: %s", attempt, ATTEMPTS, error)
            time.sleep(SLOW_DOWN_SECONDS if _asks_to_slow_down(error) else WAIT_SECONDS)
    raise AssertionError("unreachable")


def _asks_to_slow_down(error: httpx.HTTPError) -> bool:
    return (
        isinstance(error, httpx.HTTPStatusError)
        and error.response.status_code == httpx.codes.TOO_MANY_REQUESTS
    )


def newest_saved(folder: Path, suffix: str = ".csv.gz") -> Path | None:
    """Return the newest saved version of a file, to use when the source is down."""
    saved = sorted(folder.glob(f"*{suffix}"))
    return saved[-1] if saved else None

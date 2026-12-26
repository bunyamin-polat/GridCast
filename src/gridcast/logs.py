"""Log messages that people can read in a terminal and Loki can search."""

import json
import logging
import os
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime

from gridcast.config import Config

logger = logging.getLogger(__name__)

# What is running right now, such as the job and the region. Added to every message.
_context: ContextVar[dict[str, str] | None] = ContextVar("log_context", default=None)


class JsonFormatter(logging.Formatter):
    """One JSON object per line, so each part can be searched on its own."""

    def format(self, record: logging.LogRecord) -> str:
        """Return one line of JSON for each message."""
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "message": record.getMessage(),
            "logger": record.name,
            **(_context.get() or {}),
            **getattr(record, "details", {}),
        }
        if record.exc_info and record.exc_info[1]:
            problem = record.exc_info[1]
            entry["reason"] = f"{type(problem).__name__}: {problem}"
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False, default=str)


class _HideHealthChecks(logging.Filter):
    """Docker asks for /health every few seconds. That would hide everything else."""

    def filter(self, record: logging.LogRecord) -> bool:
        return "/health" not in record.getMessage()


def make_handler() -> logging.Handler:
    """Write JSON when GRIDCAST_LOG_FORMAT is "json", as in Docker. Otherwise plain text."""
    handler = logging.StreamHandler(sys.stderr)
    as_json = os.environ.get("GRIDCAST_LOG_FORMAT") == "json"
    text = logging.Formatter("%(levelname)s %(message)s")
    handler.setFormatter(JsonFormatter() if as_json else text)
    return handler


def configure_logging() -> None:
    """Send all messages to the output. Call this once at the start."""
    logging.basicConfig(level=logging.INFO, handlers=[make_handler()], force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").addFilter(_HideHealthChecks())


@contextmanager
def log_context(**values: str) -> Iterator[None]:
    """Add these values to every message inside the block."""
    token = _context.set({**(_context.get() or {}), **values})
    try:
        yield
    finally:
        _context.reset(token)


def run_job(name: str, job: Callable[[Config], None], config: Config) -> None:
    """Run a job and log when it starts, when it ends, how long it took and why it failed."""
    started = time.monotonic()

    def details() -> dict[str, dict[str, float]]:
        return {"details": {"seconds": round(time.monotonic() - started, 1)}}

    with log_context(job=name, region=config.region.key):
        logger.info("job started")
        try:
            job(config)
        except BaseException:
            logger.exception("job failed", extra=details())
            raise
        logger.info("job finished", extra=details())

import json
import logging
from pathlib import Path

import pytest

from gridcast.config import Config, load_config
from gridcast.logs import JsonFormatter, _HideHealthChecks, log_context, run_job

CONFIG = load_config("zurich", Path(__file__).parents[2] / "configs")


class Lines(logging.Handler):
    """Keeps every message the way Loki would receive it."""

    def __init__(self) -> None:
        super().__init__()
        self.setFormatter(JsonFormatter())
        self.entries: list[dict[str, object]] = []

    def emit(self, record: logging.LogRecord) -> None:
        line = self.format(record)
        assert "\n" not in line
        self.entries.append(json.loads(line))


@pytest.fixture
def lines(monkeypatch: pytest.MonkeyPatch) -> Lines:
    handler = Lines()
    logger = logging.getLogger("gridcast")
    monkeypatch.setattr(logger, "handlers", [handler])
    monkeypatch.setattr(logger, "level", logging.INFO)
    return handler


def test_every_message_in_a_job_names_the_job_and_the_region(lines: Lines) -> None:
    def job(_: Config) -> None:
        logging.getLogger("gridcast.adapters.nyiso").warning("%d hours are late", 24)

    run_job("forecast", job, CONFIG)

    messages = [entry["message"] for entry in lines.entries]
    assert messages == ["job started", "24 hours are late", "job finished"]
    assert {(entry["job"], entry["region"]) for entry in lines.entries} == {("forecast", "zurich")}
    assert lines.entries[1]["level"] == "warning"
    assert "seconds" in lines.entries[2]


def test_failed_job_logs_the_reason_and_still_fails(lines: Lines) -> None:
    def job(_: Config) -> None:
        raise ConnectionError("ewz is down")

    with pytest.raises(ConnectionError):
        run_job("forecast", job, CONFIG)

    last = lines.entries[-1]
    assert (last["level"], last["message"]) == ("error", "job failed")
    assert last["reason"] == "ConnectionError: ewz is down"
    assert "Traceback" in str(last["error"])


def test_context_ends_with_the_block(lines: Lines) -> None:
    logger = logging.getLogger("gridcast")
    with log_context(region="zurich"):
        logger.info("inside")
    logger.info("outside")

    assert [entry.get("region") for entry in lines.entries] == ["zurich", None]


def test_health_checks_are_hidden() -> None:
    def record(path: str) -> logging.LogRecord:
        return logging.LogRecord("a", 20, "", 0, "GET %s 200", (path,), None)

    assert not _HideHealthChecks().filter(record("/health"))
    assert _HideHealthChecks().filter(record("/forecast"))

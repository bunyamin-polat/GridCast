"""Counts requests and measures how long they take, for Prometheus."""

import time
from collections.abc import Awaitable, Callable, Iterator, Mapping

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Histogram, generate_latest
from prometheus_client.core import InfoMetricFamily
from prometheus_client.registry import Collector

# Our target is 100 ms, so there are more steps around it.
STEPS_IN_SECONDS = (0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.15, 0.25, 0.5, 1, 3, 10)
NOT_COUNTED = ("/live", "/ready", "/health", "/metrics")


# The labels of the model in use, for each region that has one.
ReadModels = Callable[[], Mapping[str, dict[str, str]]]


class ModelsInUse(Collector):
    """Says which model each region uses. The facts are in the labels, the value is always 1."""

    def __init__(self, read_models: ReadModels) -> None:
        self._read_models = read_models

    def collect(self) -> Iterator[InfoMetricFamily]:
        """Prometheus asks every few seconds, so a new model shows up without a restart."""
        info = InfoMetricFamily(
            "gridcast_model",
            "The model in use, and the local day it was trained",
            labels=["region"],
        )
        for region, labels in self._read_models().items():
            info.add_metric([region], labels)
        yield info


def add_metrics(app: FastAPI, read_models: ReadModels) -> None:
    """Measure every request and show the result on /metrics, with the models in use."""
    registry = CollectorRegistry()
    registry.register(ModelsInUse(read_models))
    duration = Histogram(
        "gridcast_request_duration_seconds",
        "How long the API takes to answer",
        ["path", "status"],
        buckets=STEPS_IN_SECONDS,
        registry=registry,
    )

    @app.middleware("http")
    async def measure(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        started = time.perf_counter()
        status = 500  # stays when the code below fails
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            # Unknown addresses share one name. Otherwise anyone could create endless series.
            route = request.scope.get("route")
            path = getattr(route, "path", None) or "unknown"
            if path not in NOT_COUNTED:
                duration.labels(path, str(status)).observe(time.perf_counter() - started)

    @app.get("/metrics", include_in_schema=False)
    def read_metrics() -> Response:
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

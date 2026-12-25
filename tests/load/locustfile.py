"""Load test for the API: 100 requests per second for stored forecasts, and a few scenarios.

Run it with `make load-test`. It fails when a request fails, when the API is too slow, or when
the load was lower than planned.
"""

import logging
from typing import Any

from locust import FastHttpUser, constant_throughput, events, task

MAX_P99_MS = 100
MIN_REQUESTS_PER_SECOND = 95  # a little below 100, because starting takes a moment


class ForecastReader(FastHttpUser):
    """50 users with 2 requests per second each."""

    fixed_count = 50
    wait_time = constant_throughput(2)

    @task
    def read_tomorrow(self) -> None:
        self.client.get("/forecast")


class Planner(FastHttpUser):
    """5 users who ask one "what if" question per second. They are only here as extra load."""

    fixed_count = 5
    wait_time = constant_throughput(1)

    def on_start(self) -> None:
        self.day = self.client.get("/forecast").json()["date"]

    @task
    def ask_what_if(self) -> None:
        self.client.post("/scenario", json={"date": self.day, "temperature_change_c": 5})


@events.quitting.add_listener
def check_results(environment: Any, **_: Any) -> None:  # noqa: ANN401
    total = environment.stats.total
    forecast = environment.stats.get("/forecast", "GET")
    p99 = forecast.get_response_time_percentile(0.99) or float("inf")
    logging.info(
        "/forecast: %.0f requests per second, p99 %.0f ms, %d failed requests in total",
        forecast.total_rps,
        p99,
        total.num_failures,
    )
    passed = (
        total.num_failures == 0
        and p99 < MAX_P99_MS
        and forecast.total_rps >= MIN_REQUESTS_PER_SECOND
    )
    environment.process_exit_code = 0 if passed else 1

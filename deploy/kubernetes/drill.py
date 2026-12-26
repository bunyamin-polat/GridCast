"""Tests the cluster while requests keep coming.

`make cluster-drill` breaks things on purpose. It fails when a single request fails, or when going
back to the old version takes too long. `make cluster-load` keeps the pods busy, to see the
autoscaler start more of them.
"""

import argparse
import itertools
import logging
import subprocess
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable

import httpx

ADDRESS = "http://localhost:8080"
# Mostly stored forecasts, as in real use.
NORMAL_USE = [("GET", "/forecast")] * 3 + [("POST", "/scenario")]
# Here the model has to work for every request.
HEAVY_USE = [("POST", "/scenario")]
ROLLBACK_LIMIT_SECONDS = 300
KUBECTL = ["kubectl", "--kubeconfig", ".kube/config"]

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("drill")
logging.getLogger("httpx").setLevel(logging.WARNING)


def kubectl(*arguments: str, text: str | None = None) -> str:
    done = subprocess.run(
        [*KUBECTL, *arguments], check=True, capture_output=True, text=True, input=text
    )
    return done.stdout.strip()


class Visitors:
    """Send requests all the time and count the answers."""

    def __init__(
        self, day: str | None, use: list[tuple[str, str]], users: int = 8, per_second: int = 40
    ) -> None:
        self.answers: Counter[str] = Counter()
        self.seconds: list[tuple[float, float]] = []  # when a request started, and how long it took
        self._question = {"date": day, "temperature_change_c": 5}
        self._pause = users / per_second
        self._stop = threading.Event()
        self._requests = itertools.cycle(use)
        self._lock = threading.Lock()
        self._threads = [threading.Thread(target=self._visit, daemon=True) for _ in range(users)]

    def __enter__(self) -> "Visitors":
        for thread in self._threads:
            thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        for thread in self._threads:
            thread.join()

    def _visit(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                method, path = next(self._requests)
            body = self._question if method == "POST" else None
            started = time.monotonic()
            try:
                # A new connection each time, so the requests are spread over all pods.
                answer = httpx.request(method, ADDRESS + path, json=body, timeout=10)
                result = "ok" if answer.status_code == 200 else str(answer.status_code)
            except httpx.HTTPError as error:
                result = type(error).__name__
            with self._lock:
                self.answers[result] += 1
                self.seconds.append((started, time.monotonic() - started))
            self._stop.wait(self._pause)


def wait_until_ready(at_least: int = 2) -> None:
    kubectl("rollout", "status", "deployment/api", "--timeout=180s")
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        ready = kubectl("get", "deployment", "api", "--output=jsonpath={.status.readyReplicas}")
        if int(ready or 0) >= at_least:
            return
        time.sleep(0.5)
    raise TimeoutError(f"fewer than {at_least} pods are ready")


def delete_a_pod() -> None:
    pods = kubectl("get", "pods", "--selector=app=api,track=stable", "--output=name").split()
    kubectl("delete", pods[0], "--wait=false")
    time.sleep(3)
    wait_until_ready()


def start_a_new_version() -> None:
    kubectl("rollout", "restart", "deployment/api")
    wait_until_ready()


def go_back() -> None:
    kubectl("rollout", "undo", "deployment/api")
    wait_until_ready()


def start_a_broken_version() -> None:
    # There are no settings with this name, so the program stops right away.
    kubectl("set", "env", "deployment/api", "GRIDCAST_ENVIRONMENT=broken")
    time.sleep(20)
    kubectl("rollout", "undo", "deployment/api")
    wait_until_ready()


STEPS: dict[str, Callable[[], None]] = {
    "delete a pod": delete_a_pod,
    "start a new version": start_a_new_version,
    "go back to the old version": go_back,
    "start a broken version, wait 20 s, go back": start_a_broken_version,
}


def break_things(day: str | None) -> int:
    """Run every step and return how many requests failed."""
    # A new database has no forecasts yet, for example in CI.
    use = NORMAL_USE if day else [("GET", "/regions")]
    failed = 0
    for name, step in STEPS.items():
        with Visitors(day, use) as visitors:
            time.sleep(3)
            started = time.monotonic()
            step()
            seconds = time.monotonic() - started
            time.sleep(8)  # old pods are still going away
        good = visitors.answers.pop("ok", 0)
        bad = visitors.answers.total()
        failed += bad
        details = f" {dict(visitors.answers)}" if bad else ""
        logger.info("%-44s %3.0f s  %4d answers, %d failed%s", name, seconds, good, bad, details)
        if step is go_back and seconds > ROLLBACK_LIMIT_SECONDS:
            logger.error("going back took longer than %d seconds", ROLLBACK_LIMIT_SECONDS)
            failed += 1
    return failed


def keep_busy(day: str, seconds: int = 120, every: int = 15) -> int:
    """Show the number of pods and the speed over time, and return how many requests failed."""
    with Visitors(day, HEAVY_USE, users=40, per_second=60) as visitors:
        for passed in range(every, seconds + 1, every):
            since = time.monotonic()
            time.sleep(every)
            took = sorted(took for started, took in visitors.seconds if started >= since)
            pods = kubectl("get", "deployment", "api", "--output=jsonpath={.status.readyReplicas}")
            logger.info(
                "after %3d s: %s pods, %3.0f answers per second, half within %4.0f ms, 95%% within"
                " %4.0f ms",
                passed,
                pods,
                len(took) / every,
                1000 * took[len(took) // 2],
                1000 * took[int(len(took) * 0.95)],
            )
    visitors.answers.pop("ok", None)
    logger.info("failed requests: %s", dict(visitors.answers) or "none")
    return visitors.answers.total()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--load", action="store_true", help="keep the pods busy for two minutes")
    test = keep_busy if parser.parse_args().load else break_things
    wait_until_ready()
    day = httpx.get(f"{ADDRESS}/forecast", timeout=30).json().get("date")
    sys.exit(1 if test(day) else 0)


if __name__ == "__main__":
    main()

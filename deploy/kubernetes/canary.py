"""Gives a new version a part of the requests first: `make canary`.

One pod with the new version runs next to the old pods for a minute. It only replaces them when it
makes no more errors and is not much slower. Otherwise it is removed, and the old version stays.
"""

import argparse
import json
import logging
import subprocess
import sys
import time
from dataclasses import dataclass

import httpx
from drill import ADDRESS, NORMAL_USE, Visitors, kubectl, wait_until_ready
from prometheus_client.parser import text_string_to_metric_families

SECONDS = 60
# With fewer answers than this, we do not know enough to decide.
MIN_ANSWERS = 100
MAX_MORE_ERRORS = 0.01
MAX_SLOWDOWN = 1.5

logger = logging.getLogger("canary")


@dataclass(frozen=True)
class Answers:
    """What the pods of one version did."""

    count: float = 0
    errors: float = 0
    seconds: float = 0

    def __add__(self, other: "Answers") -> "Answers":
        return Answers(
            self.count + other.count, self.errors + other.errors, self.seconds + other.seconds
        )

    def __sub__(self, other: "Answers") -> "Answers":
        return Answers(
            self.count - other.count, self.errors - other.errors, self.seconds - other.seconds
        )

    @property
    def error_share(self) -> float:
        return self.errors / self.count if self.count else 0

    @property
    def average_ms(self) -> float:
        return 1000 * self.seconds / self.count if self.count else 0


def read_metrics(text: str) -> Answers:
    """Add up the numbers that one pod shows on /metrics."""
    total = Answers()
    for family in text_string_to_metric_families(text):
        for sample in family.samples:
            if sample.name == "gridcast_request_duration_seconds_count":
                failed = sample.value if sample.labels["status"].startswith("5") else 0
                total += Answers(count=sample.value, errors=failed)
            elif sample.name == "gridcast_request_duration_seconds_sum":
                total += Answers(seconds=sample.value)
    return total


def find_problems(old: Answers, new: Answers) -> list[str]:
    """Return the reasons why the new version should not be used."""
    if new.count < MIN_ANSWERS:
        return [f"only {new.count:.0f} answers, at least {MIN_ANSWERS} are needed"]
    problems = []
    if new.error_share > old.error_share + MAX_MORE_ERRORS:
        problems.append(f"{new.error_share:.1%} errors, the old version has {old.error_share:.1%}")
    if new.average_ms > MAX_SLOWDOWN * old.average_ms:
        problems.append(f"{new.average_ms:.0f} ms per answer, the old {old.average_ms:.0f} ms")
    return problems


def ask_pods(track: str) -> dict[str, Answers]:
    """Return the numbers of each running pod of one version."""
    selector = f"--selector=app=api,track={track}"
    pods = json.loads(kubectl("get", "pods", selector, "--output=json"))["items"]
    path = "/api/v1/namespaces/default/pods/{}:8000/proxy/metrics"
    names = [
        pod["metadata"]["name"]
        for pod in pods
        if pod["status"]["phase"] == "Running" and "deletionTimestamp" not in pod["metadata"]
    ]
    return {name: read_metrics(kubectl("get", "--raw", path.format(name))) for name in names}


def compare_counts(before: dict[str, Answers], after: dict[str, Answers]) -> Answers:
    """Add up what happened in between. The autoscaler can start or stop a pod meanwhile."""
    return sum((now - before.get(name, Answers()) for name, now in after.items()), Answers())


def start_canary(image: str, broken: bool) -> None:
    """Copy the settings of the old version, and only change the image."""
    old = json.loads(kubectl("get", "deployment", "api", "--output=json"))
    labels = {"app": "api", "track": "canary"}
    spec = old["spec"] | {"replicas": 1, "selector": {"matchLabels": labels}}
    spec["template"]["metadata"] = {"labels": labels}
    spec["template"]["spec"]["containers"][0]["image"] = image
    if broken:
        # The pod starts and looks healthy, but it cannot find MLflow, so it has no model.
        spec["template"]["spec"]["hostAliases"] = [{"ip": "127.0.0.1", "hostnames": ["mlflow"]}]
    canary = {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": "api-canary", "labels": labels},
        "spec": spec,
    }
    kubectl("apply", "--filename=-", text=json.dumps(canary))
    kubectl("rollout", "status", "deployment/api-canary", "--timeout=120s")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="the new version, already loaded into the cluster")
    parser.add_argument("--broken", action="store_true", help="test it with a version that fails")
    arguments = parser.parse_args()

    wait_until_ready()
    day = httpx.get(f"{ADDRESS}/forecast", timeout=30).json().get("date")
    try:
        try:
            start_canary(arguments.image, arguments.broken)
        except subprocess.CalledProcessError:
            logger.error("the old version stays: the new one did not start within two minutes")
            return 1
        before = {track: ask_pods(track) for track in ("stable", "canary")}
        logger.info("the new version gets a part of the requests for %d seconds", SECONDS)
        with Visitors(day, NORMAL_USE if day else [("GET", "/regions")]):
            time.sleep(SECONDS)
        old, new = (
            compare_counts(before[track], ask_pods(track)) for track in ("stable", "canary")
        )
        for name, seen in (("old", old), ("new", new)):
            logger.info(
                "%s version: %5.0f answers, %5.1f%% errors, %3.0f ms on average",
                name,
                seen.count,
                100 * seen.error_share,
                seen.average_ms,
            )
        problems = find_problems(old, new)
        if problems:
            logger.error("the old version stays: %s", "; ".join(problems))
            return 1
        kubectl("set", "image", "deployment/api", f"api={arguments.image}")
        wait_until_ready()
        logger.info("the new version is in use: %s", arguments.image)
        return 0
    finally:
        # Wait until the pod is really gone, so it does not get in the way of the next one.
        kubectl("delete", "deployment/api-canary", "--ignore-not-found", "--cascade=foreground")


if __name__ == "__main__":
    sys.exit(main())

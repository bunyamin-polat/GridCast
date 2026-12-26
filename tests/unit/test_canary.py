import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[2] / "deploy" / "kubernetes"))
from canary import Answers, compare_counts, find_problems, read_metrics

METRICS = """
# TYPE gridcast_request_duration_seconds histogram
gridcast_request_duration_seconds_bucket{le="+Inf",path="/forecast",status="200"} 90
gridcast_request_duration_seconds_count{path="/forecast",status="200"} 90
gridcast_request_duration_seconds_sum{path="/forecast",status="200"} 1.5
gridcast_request_duration_seconds_count{path="/scenario",status="503"} 10
gridcast_request_duration_seconds_sum{path="/scenario",status="503"} 0.5
"""
OLD = Answers(count=1_000, errors=0, seconds=20)


def test_numbers_of_a_pod_are_added_up() -> None:
    answers = read_metrics(METRICS)

    assert answers == Answers(count=100, errors=10, seconds=2.0)
    assert (answers.error_share, answers.average_ms) == (0.1, 20)


def test_a_new_version_that_is_as_good_has_no_problems() -> None:
    assert find_problems(OLD, Answers(count=300, errors=1, seconds=7)) == []


@pytest.mark.parametrize(
    ("new", "reason"),
    [
        (Answers(count=300, errors=75, seconds=6), "25.0% errors"),
        (Answers(count=300, errors=0, seconds=12), "40 ms per answer, the old 20 ms"),
        (Answers(count=99, errors=0, seconds=2), "only 99 answers"),
    ],
    ids=["errors", "slow", "too little to decide"],
)
def test_a_worse_new_version_is_not_used(new: Answers, reason: str) -> None:
    [problem] = find_problems(OLD, new)

    assert reason in problem


def test_only_what_happened_in_between_counts() -> None:
    before = {"old": Answers(count=100, seconds=1), "stopped": Answers(count=500, seconds=5)}
    after = {"old": Answers(count=150, seconds=2), "started": Answers(count=30, seconds=1)}

    assert compare_counts(before, after) == Answers(count=80, seconds=2)

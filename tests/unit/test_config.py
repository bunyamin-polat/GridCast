from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from gridcast.config import Period, Split, load_config

BASE_CONFIG = Path(__file__).parents[2] / "configs" / "base.yaml"


def make_split(validation_start: date) -> Split:
    return Split(
        train=Period(start=date(2024, 1, 1), end=date(2024, 1, 31)),
        validation=Period(start=validation_start, end=date(2024, 2, 29)),
        test=Period(start=date(2024, 3, 1), end=date(2024, 3, 31)),
    )


def test_base_config_loads() -> None:
    config = load_config(BASE_CONFIG)

    assert config.timezone.key == "America/New_York"
    assert config.split.train.start == date(2021, 4, 1)
    assert config.split.test.end == date(2026, 11, 30)


def test_periods_that_follow_each_other_are_accepted() -> None:
    assert make_split(date(2024, 2, 1)).validation.start == date(2024, 2, 1)


@pytest.mark.parametrize(
    "validation_start",
    [date(2024, 1, 31), date(2024, 2, 2)],
    ids=["overlap", "gap"],
)
def test_overlap_or_gap_between_periods_is_rejected(validation_start: date) -> None:
    with pytest.raises(ValidationError, match="validation must start on 2024-02-01"):
        make_split(validation_start)


def test_period_that_ends_before_it_starts_is_rejected() -> None:
    with pytest.raises(ValidationError, match="after it ends"):
        Period(start=date(2024, 2, 1), end=date(2024, 1, 1))


def test_unknown_setting_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(BASE_CONFIG.read_text(encoding="utf-8") + "\ntimezon: UTC\n", encoding="utf-8")

    with pytest.raises(ValidationError, match="timezon"):
        load_config(path)


def test_backtest_must_start_with_the_validation_period(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    text = BASE_CONFIG.read_text(encoding="utf-8")
    path.write_text(text.replace("[2025-02-01, ", "[2025-03-01, "), encoding="utf-8")

    with pytest.raises(ValidationError, match="must cover exactly the validation period"):
        load_config(path)


def test_extending_file_changes_only_what_it_lists() -> None:
    base = load_config(BASE_CONFIG)

    docker = load_config(BASE_CONFIG.with_name("compose.yaml"))

    assert (docker.database.host, docker.database.name) == ("postgres", base.database.name)
    assert docker.split == base.split
    assert [path.name for path in docker.sources] == ["base.yaml", "compose.yaml"]

import shutil
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from gridcast.config import Period, Split, list_regions, load_config

CONFIGS = Path(__file__).parents[2] / "configs"


def make_split(validation_start: date) -> Split:
    return Split(
        train=Period(start=date(2024, 1, 1), end=date(2024, 1, 31)),
        validation=Period(start=validation_start, end=date(2024, 2, 29)),
        test=Period(start=date(2024, 3, 1), end=date(2024, 3, 31)),
    )


def test_new_york_loads() -> None:
    config = load_config("new_york", CONFIGS)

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


def copy_configs(folder: Path, region_change: tuple[str, str]) -> Path:
    """Copy the real settings and change one text in the file of New York."""
    copy = folder / "configs"
    shutil.copytree(CONFIGS, copy)
    path = copy / "regions" / "new_york.yaml"
    text = path.read_text(encoding="utf-8")
    assert region_change[0] in text
    path.write_text(text.replace(*region_change), encoding="utf-8")
    return copy


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (("timezone:", "timezon:"), "timezon"),
        (("[2025-02-01, ", "[2025-03-01, "), "must cover exactly the validation period"),
        (("key: new_york", "key: ../secret"), "region.key"),
        (("published_after_hours: 2", "published_after_hours: 30"), "published too late"),
        (("history_days: 23", "history_days: 15"), "history_days must be at least 22"),
        (("gap_hours: 48", "gap_hours: 24"), "backtest gap must be at least"),
    ],
    ids=[
        "misspelled setting",
        "backtest starts late",
        "unsafe key",
        "demand too late",
        "too little history",
        "gap too short",
    ],
)
def test_wrong_settings_are_rejected(tmp_path: Path, change: tuple[str, str], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        load_config("new_york", copy_configs(tmp_path, change))


@pytest.mark.parametrize("region", list_regions(CONFIGS))
def test_every_region_loads_and_has_its_own_places(region: str) -> None:
    config = load_config(region, CONFIGS)

    # The file name, the key, the folders and the model name must all belong to this region.
    assert config.region.key == region
    folders = (config.raw_weather, config.interim, config.reports, config.saved_models)
    assert {folder.name for folder in folders} == {region}
    assert config.registry.model_name == f"gridcast-{region.replace('_', '-')}"


def test_environment_changes_only_what_it_lists(monkeypatch: pytest.MonkeyPatch) -> None:
    normal = load_config("new_york", CONFIGS)

    monkeypatch.setenv("GRIDCAST_ENVIRONMENT", "compose")
    docker = load_config("new_york", CONFIGS)

    assert (docker.database.host, docker.database.name) == ("postgres", normal.database.name)
    assert docker.registry.model_name == normal.registry.model_name
    assert docker.split == normal.split
    assert [path.name for path in docker.sources] == [
        "base.yaml",
        "new_york.yaml",
        "compose.yaml",
    ]

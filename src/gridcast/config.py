"""Loads and checks the settings in configs/."""

import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Self
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from gridcast.adapters.registry import RegistrySettings
from gridcast.core.features import SAFE_LAG_HOURS, FeatureSettings


class _Settings(BaseModel):
    # A typo in the YAML file is an error, and settings cannot change after loading.
    model_config = ConfigDict(extra="forbid", frozen=True)


class Period(_Settings):
    """A range of local days. Both ends are included."""

    start: date
    end: date

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.start > self.end:
            raise ValueError(f"period starts ({self.start}) after it ends ({self.end})")
        return self


class Split(_Settings):
    """The train, validation and test periods, in time order and without gaps."""

    train: Period
    validation: Period
    test: Period

    @model_validator(mode="after")
    def _check_periods_follow_each_other(self) -> Self:
        for name, earlier, later in (
            ("validation", self.train, self.validation),
            ("test", self.validation, self.test),
        ):
            expected = earlier.end + timedelta(days=1)
            if later.start != expected:
                raise ValueError(f"{name} must start on {expected}, not {later.start}")
        return self


class PlausibleRange(_Settings):
    """Values outside this range are errors in the source data."""

    min: float
    max: float

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.min >= self.max:
            raise ValueError(f"min ({self.min}) must be below max ({self.max})")
        return self


class Demand(_Settings):
    region: str
    period: Period
    plausible_mwh: PlausibleRange
    max_missing_share: float = Field(ge=0, le=1)


class Point(_Settings):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class Weather(Point):
    """The main point of a region, and more points for a region with different climates."""

    other_points: dict[str, Point] = {}
    model: str
    period: Period
    complete_from: date
    max_missing_share: float = Field(ge=0, le=1)


class Backtest(_Settings):
    block_starts: tuple[date, ...] = Field(min_length=1)
    gap_hours: int = Field(ge=SAFE_LAG_HOURS)


class Models(_Settings):
    seed: int
    final: str
    parameters: dict[str, dict[str, float | int]]


class Tuning(_Settings):
    trials: dict[str, int]
    space: dict[str, dict[str, list[float | int]]]


class Evaluation(_Settings):
    peak_hours: tuple[int, ...]
    extreme_share: float = Field(gt=0, lt=0.5)


class Gate(_Settings):
    min_improvement: float = Field(ge=0, lt=1)
    temperature_change_c: float = Field(gt=0)


class Retraining(_Settings):
    window_days: int = Field(ge=14, multiple_of=7)
    alert_ratio: float = Field(gt=1)


class Forecast(_Settings):
    history_days: int = Field(ge=22)
    max_missing_hours: int = Field(ge=0)


class Schedule(_Settings):
    forecast: str
    compare: str
    retrain: str


class Database(_Settings):
    host: str
    port: int
    name: str


class Serving(_Settings):
    min_connections: int = Field(ge=1)
    max_connections: int = Field(ge=1)
    wait_seconds: float = Field(gt=0)
    model_refresh_seconds: float = Field(ge=0)
    keep_answers_seconds: float = Field(ge=0)


class Paths(_Settings):
    raw: Path
    interim: Path
    reports: Path
    models: Path


class Region(_Settings):
    # The key is part of folder names, addresses and database rows.
    key: str = Field(pattern=r"^[a-z][a-z_]*$")
    name: str


class Config(_Settings):
    """All settings for one region."""

    sources: tuple[Path, ...]  # the files these settings came from
    region: Region
    timezone: ZoneInfo
    split: Split
    demand: Demand
    weather: Weather
    features: FeatureSettings
    backtest: Backtest
    models: Models
    tuning: Tuning
    evaluation: Evaluation
    gate: Gate
    retraining: Retraining
    forecast: Forecast
    schedule: Schedule
    database: Database
    serving: Serving
    registry: RegistrySettings
    paths: Paths

    @property
    def raw_weather(self) -> Path:
        return self.paths.raw / "weather" / self.region.key

    @property
    def interim(self) -> Path:
        return self.paths.interim / self.region.key

    @property
    def reports(self) -> Path:
        return self.paths.reports / self.region.key

    @property
    def saved_models(self) -> Path:
        return self.paths.models / self.region.key

    @model_validator(mode="after")
    def _check_blocks_fill_the_validation_period(self) -> Self:
        starts, validation = self.backtest.block_starts, self.split.validation
        if list(starts) != sorted(set(starts)):
            raise ValueError("backtest blocks must be in time order")
        if starts[0] != validation.start or starts[-1] > validation.end:
            raise ValueError("backtest blocks must cover exactly the validation period")
        return self


CONFIG_FOLDER = Path("configs")


def list_regions(folder: Path = CONFIG_FOLDER) -> list[str]:
    """Return the key of every region that has a settings file."""
    return sorted(path.stem for path in (folder / "regions").glob("*.yaml"))


def load_config(region: str, folder: Path = CONFIG_FOLDER) -> Config:
    """Return the checked settings of one region.

    They come from base.yaml, then the file of the region. GRIDCAST_ENVIRONMENT can name one more
    file, such as "compose", for settings that depend on where the code runs.
    """
    sources = [folder / "base.yaml", folder / "regions" / f"{region}.yaml"]
    environment = os.environ.get("GRIDCAST_ENVIRONMENT")
    if environment:
        sources.append(folder / f"{environment}.yaml")

    settings: dict[str, Any] = {"sources": sources}
    for path in sources:
        settings = _merge(settings, yaml.safe_load(path.read_text(encoding="utf-8")))
    return Config.model_validate(settings)


def load_all_configs(folder: Path = CONFIG_FOLDER) -> dict[str, Config]:
    """Return the settings of every region, by key."""
    return {region: load_config(region, folder) for region in list_regions(folder)}


def _merge(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in changes.items():
        both_are_groups = isinstance(value, dict) and isinstance(merged.get(key), dict)
        merged[key] = _merge(merged[key], value) if both_are_groups else value
    return merged

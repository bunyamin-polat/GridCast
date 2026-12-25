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


class Weather(_Settings):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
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


class Config(_Settings):
    sources: tuple[Path, ...]  # the files these settings came from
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

    @model_validator(mode="after")
    def _check_blocks_fill_the_validation_period(self) -> Self:
        starts, validation = self.backtest.block_starts, self.split.validation
        if list(starts) != sorted(set(starts)):
            raise ValueError("backtest blocks must be in time order")
        if starts[0] != validation.start or starts[-1] > validation.end:
            raise ValueError("backtest blocks must cover exactly the validation period")
        return self


DEFAULT_CONFIG = Path("configs/base.yaml")


def config_path() -> Path:
    """Return the file named in GRIDCAST_CONFIG, or the default."""
    return Path(os.environ.get("GRIDCAST_CONFIG", DEFAULT_CONFIG))


def load_config(path: Path) -> Config:
    """Read a YAML file and return checked settings.

    A file with `extends: other.yaml` only lists what is different from the other file.
    """
    settings, sources = _read(path)
    return Config.model_validate({**settings, "sources": sources})


def _read(path: Path) -> tuple[dict[str, Any], tuple[Path, ...]]:
    settings = yaml.safe_load(path.read_text(encoding="utf-8"))
    parent = settings.pop("extends", None)
    if parent is None:
        return settings, (path,)
    base, sources = _read(path.parent / parent)
    return _merge(base, settings), (*sources, path)


def _merge(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in changes.items():
        both_are_groups = isinstance(value, dict) and isinstance(merged.get(key), dict)
        merged[key] = _merge(merged[key], value) if both_are_groups else value
    return merged

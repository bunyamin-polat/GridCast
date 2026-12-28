"""Loads and checks the settings in configs/."""

import os
from datetime import date, timedelta
from math import ceil
from pathlib import Path
from typing import Any, Literal, Self
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from gridcast.adapters.registry import RegistrySettings
from gridcast.core.features import FeatureSettings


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
    """Where demand comes from, and what a normal value is."""

    source: Literal["nyiso", "ewz"]
    # Our name for each zone of the region, and its name in the source.
    zones: dict[str, str] = {}
    # How many hours after its start an hour is published, in the slowest normal case.
    published_after_hours: int = Field(ge=1)
    period: Period
    plausible_mwh: PlausibleRange
    max_missing_share: float = Field(ge=0, le=1)


class Point(_Settings):
    """A place on the map."""

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


# Which forecast of each hour a model gets, and the table with it. "newest" is the newest one that
# is published at 10:00. The models in use must keep the choice they were trained with.
WeatherChoice = Literal["two_days_before", "newest"]
WEATHER_TABLES: dict[WeatherChoice, str] = {
    "two_days_before": "weather",
    "newest": "weather_newest",
}


class Weather(Point):
    """The main point of a region, and more points for a region with different climates."""

    other_points: dict[str, Point] = {}
    model: str
    forecasts: WeatherChoice
    # How many hours after its start a run of the weather model is published completely.
    published_after_hours: float = Field(gt=0, lt=24)
    period: Period
    complete_from: date
    max_missing_share: float = Field(ge=0, le=1)


class Backtest(_Settings):
    """The blocks that a model forecasts one after the other."""

    # Blocks before the validation period. They only show how large the errors usually are.
    earlier_block_starts: tuple[date, ...] = Field(min_length=1)
    block_starts: tuple[date, ...] = Field(min_length=1)
    gap_hours: int


class Models(_Settings):
    """The model in use, the one in the background, and the settings of all models."""

    seed: int
    final: str
    # A model that forecasts in the background, to see how good it is on real mornings.
    shadow: str | None = None
    parameters: dict[str, dict[str, float | int]]


class Search(_Settings):
    """Which settings of a model to try, and how many random combinations of them."""

    trials: int = Field(ge=1)
    space: dict[str, list[float | int]]


class Evaluation(_Settings):
    """The hours and days that are scored on their own."""

    peak_hours: tuple[int, ...]
    extreme_share: float = Field(gt=0, lt=0.5)


class Gate(_Settings):
    """What a model must reach before it can be used."""

    min_improvement: float = Field(ge=0, lt=1)
    temperature_change_c: float = Field(gt=0)


class Retraining(_Settings):
    """When a new model competes, and when we worry about the current one."""

    window_days: int = Field(ge=14, multiple_of=7)
    alert_ratio: float = Field(gt=1)
    wait_days: int = Field(ge=1)


class Forecast(_Settings):
    """How much demand the daily forecast loads, and how it fills missing hours."""

    history_days: int
    max_missing_hours: int = Field(ge=0)
    fill_from_days_back: tuple[int, ...]


class Schedule(_Settings):
    """When the jobs run, in local time."""

    forecast: str
    # Looks whether the forecast is there, and makes it when it is missing.
    catch_up: str
    compare: str
    retrain: str


class Database(_Settings):
    """How to reach Postgres. User and password come from the environment."""

    host: str
    port: int
    name: str


class Serving(_Settings):
    """How the API uses its connections, and how long it keeps answers."""

    min_connections: int = Field(ge=1)
    max_connections: int = Field(ge=1)
    wait_seconds: float = Field(gt=0)
    model_refresh_seconds: float = Field(ge=0)
    keep_answers_seconds: float = Field(ge=0)


class Paths(_Settings):
    """The folders for data, reports and models."""

    raw: Path
    interim: Path
    reports: Path
    models: Path


class Region(_Settings):
    """The key of a region and its name for people."""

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
    search: dict[str, Search]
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
        """The folder with the downloaded weather of this region."""
        return self.paths.raw / "weather" / self.region.key

    def with_weather(self, choice: WeatherChoice) -> Self:
        """Return the same settings with the other choice of weather forecasts."""
        weather = Weather(**(self.weather.model_dump() | {"forecasts": choice}))
        return self.model_copy(update={"weather": weather})

    @property
    def interim(self) -> Path:
        """The folder with the cleaned tables of this region."""
        return self.paths.interim / self.region.key

    @property
    def reports(self) -> Path:
        """The folder with the reports of this region."""
        return self.paths.reports / self.region.key

    @property
    def saved_models(self) -> Path:
        """The folder with the saved copies of models of this region."""
        return self.paths.models / self.region.key

    @model_validator(mode="after")
    def _check_blocks_fill_the_validation_period(self) -> Self:
        starts, validation = self.backtest.block_starts, self.split.validation
        if list(starts) != sorted(set(starts)):
            raise ValueError("backtest blocks must be in time order")
        if starts[0] != validation.start or starts[-1] > validation.end:
            raise ValueError("backtest blocks must cover exactly the validation period")
        earlier = self.backtest.earlier_block_starts
        if list(earlier) != sorted(set(earlier)):
            raise ValueError("the earlier backtest blocks must be in time order")
        if earlier[0] <= self.split.train.start or earlier[-1] >= validation.start:
            raise ValueError("the earlier backtest blocks must be inside the training period")
        return self

    @model_validator(mode="after")
    def _check_every_zone_has_weather(self) -> Self:
        without = set(self.demand.zones) - set(self.weather.other_points)
        if len(without) > 1:
            raise ValueError(f"only one zone can use the main weather point, not {sorted(without)}")
        if "zones" in (self.models.final, self.models.shadow) and not self.demand.zones:
            raise ValueError("this region has no zones, so it needs another model")
        return self

    @model_validator(mode="after")
    def _check_time_limits_fit_together(self) -> Self:
        safe = self.features.safe_lag_hours
        if self.backtest.gap_hours < safe:
            raise ValueError(f"the backtest gap must be at least the safe lag of {safe} hours")
        # At 10:00 the day before, the last hour of the forecast day is up to 38 hours away.
        if self.demand.published_after_hours > safe - 38:
            raise ValueError("demand is published too late for this safe lag")
        # The simple forecast looks at three weeks, starting with the newest one that is known.
        weeks = ceil(safe / 168) + 2
        needed = max(ceil(self.features.longest_look_back_hours / 24), 7 * weeks) + 1
        if self.forecast.history_days < needed:
            raise ValueError(f"history_days must be at least {needed}")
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

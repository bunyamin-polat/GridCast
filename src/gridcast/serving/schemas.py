"""What the API accepts and returns."""

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RegionResponse(BaseModel):
    key: str = Field(description="Use this in the other requests")
    name: str
    timezone: str


class HourForecast(BaseModel):
    time: dt.datetime = Field(description="Start of the hour, in local time")
    forecast_mwh: float


class DayForecastResponse(BaseModel):
    region: str
    date: dt.date
    source: Literal["model", "fallback"] = Field(
        description='"fallback" means at least one hour is simply the same hour last week'
    )
    model_version: str
    issued_at: dt.datetime = Field(description="Only data known at this moment was used")
    hours: list[HourForecast] = Field(description="23, 24 or 25 hours, as clocks can change")


class ScenarioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    region: str = "new_york"
    date: dt.date
    temperature_change_c: float = Field(
        ge=-15, le=15, description="How much warmer (or colder, below zero) the whole day is"
    )


class ScenarioHour(BaseModel):
    time: dt.datetime
    forecast_mwh: float
    scenario_mwh: float


class ScenarioResponse(BaseModel):
    region: str
    date: dt.date
    temperature_change_c: float
    model_version: str
    average_change_mwh: float
    hours: list[ScenarioHour]


class HealthResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    database: bool
    models: dict[str, str | None] = Field(
        description="Model version in use per region. Empty when none could be loaded"
    )

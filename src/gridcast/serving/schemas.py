"""What the API accepts and returns."""

import datetime as dt
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# Days far away cannot be turned into hours in UTC.
Day = Annotated[dt.date, Field(ge=dt.date(2000, 1, 1), le=dt.date(2100, 1, 1))]


class RegionResponse(BaseModel):
    key: str = Field(description="Use this in the other requests")
    name: str
    timezone: str


class HourForecast(BaseModel):
    time: dt.datetime = Field(description="Start of the hour, in local time")
    forecast_mwh: float
    temperature_c: float | None = Field(description="Weather forecast. Empty for a fallback")
    low_mwh: float | None = Field(
        description="8 out of 10 times, the real value is between this and `high_mwh`"
    )
    high_mwh: float | None


class DayForecastResponse(BaseModel):
    region: str
    date: dt.date
    source: Literal["model", "fallback"] = Field(
        description='"fallback" means at least one hour is simply the same hour last week'
    )
    model_version: str
    issued_at: dt.datetime = Field(description="Only data known at this moment was used")
    hours: list[HourForecast] = Field(description="23, 24 or 25 hours, as clocks can change")


class KnownHour(BaseModel):
    time: dt.datetime
    forecast_mwh: float
    demand_mwh: float | None = Field(description="Empty when the source has no value")
    calculated_later: bool = Field(
        description="The forecast was made after the day, with what was known the day before"
    )


class PerformanceResponse(BaseModel):
    region: str
    recent_average_mwh: float = Field(description="Average hour of the last three weeks")
    first_day: dt.date
    last_day: dt.date
    error_mwh: float = Field(description="Average error per hour between these days")
    error_share: float = Field(description="The same error as a share of demand")
    simple_error_share: float = Field(
        description="Error of the simple forecast: the same hour in the newest known week"
    )
    simple_weeks_back: int
    last_week: list[KnownHour] = Field(description="The last seven days with known demand")


class HistoryResponse(BaseModel):
    region: str
    hours: list[KnownHour] = Field(description="Forecast and real use, up to 28 known days")


class ScenarioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    region: str = "new_york"
    date: Day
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

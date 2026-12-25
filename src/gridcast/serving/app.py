"""The web API: tomorrow's forecast, and "what if it is warmer?"."""

import datetime as dt
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractContextManager, asynccontextmanager
from typing import Annotated

import pandas as pd
import psycopg
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout

from gridcast.adapters.forecast_store import ForecastStore
from gridcast.adapters.registry import RegisteredModel
from gridcast.config import Config
from gridcast.core.calendar import hours_in_days
from gridcast.core.features import change_temperature
from gridcast.serving.current_model import CurrentModel
from gridcast.serving.recent_answers import RecentAnswers
from gridcast.serving.schemas import (
    DayForecastResponse,
    HealthResponse,
    HourForecast,
    ScenarioHour,
    ScenarioRequest,
    ScenarioResponse,
)

logger = logging.getLogger(__name__)

OpenStore = Callable[[], AbstractContextManager[ForecastStore]]


def create_app(
    config: Config,
    open_store: OpenStore,
    model: CurrentModel,
    start: Callable[[], None] = lambda: None,
    stop: Callable[[], None] = lambda: None,
) -> FastAPI:
    """Build the API. Database and model are passed in, so tests can replace them."""
    answers = RecentAnswers(config.serving.keep_answers_seconds)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        start()
        yield
        stop()

    app = FastAPI(
        title="GridCast",
        description="Hourly electricity demand forecast for New York. "
        "Weather data by Open-Meteo.com (CC BY 4.0), demand data by EIA.",
        lifespan=lifespan,
    )

    @app.exception_handler(psycopg.OperationalError)
    @app.exception_handler(PoolTimeout)
    def database_is_down(_: Request, error: Exception) -> JSONResponse:
        logger.error("database error: %s", error)
        return JSONResponse({"detail": "the database is not available"}, status_code=503)

    @app.exception_handler(psycopg.errors.UndefinedTable)
    def nothing_stored_yet(_: Request, __: Exception) -> JSONResponse:
        # The first forecast creates the tables. Before that, the database is empty.
        return JSONResponse({"detail": "no forecast has been stored yet"}, status_code=404)

    def day_limits(day: dt.date) -> tuple[dt.datetime, dt.datetime]:
        hours = hours_in_days(day, day, config.timezone)
        return hours[0].to_pydatetime(), (hours[-1] + pd.Timedelta(hours=1)).to_pydatetime()

    @app.get("/forecast", response_model=DayForecastResponse)
    def read_forecast(
        date: Annotated[
            dt.date | None, Query(description="Day in New York. Tomorrow when left out.")
        ] = None,
    ) -> Response:
        """Return the stored forecast for one day."""
        day = date or dt.datetime.now(config.timezone).date() + dt.timedelta(days=1)
        answer = answers.get(day)
        if answer is not None:
            return Response(answer, media_type="application/json")

        with open_store() as store:
            rows = store.read_rows(*day_limits(day))
        if not rows:
            raise HTTPException(404, f"there is no forecast for {day}")
        fallback = any(row["source"] == "fallback" for row in rows)
        body = DayForecastResponse(
            date=day,
            source="fallback" if fallback else "model",
            model_version=rows[-1]["model_version"],
            issued_at=rows[-1]["issue_time"].astimezone(config.timezone),
            hours=[
                HourForecast(
                    time=row["time"].astimezone(config.timezone),
                    forecast_mwh=round(row["forecast_mwh"], 1),
                )
                for row in rows
            ],
        )
        answer = body.model_dump_json().encode()
        answers.save(day, answer)
        return Response(answer, media_type="application/json")

    @app.post("/scenario")
    def ask_what_if(request: ScenarioRequest) -> ScenarioResponse:
        """Ask the model again for a day that is warmer or colder than forecast.

        Only the temperature changes. Humidity, wind and clouds stay the same.
        """
        with open_store() as store:
            features = store.read_inputs(*day_limits(request.date))
        if features.empty:
            raise HTTPException(404, f"there are no model inputs for {request.date}")
        current = load_model()
        # The database does not keep the order of the features, and the model needs its own order.
        names = list(current.model.feature_names_in_)
        if not set(names) <= set(features.columns):
            raise HTTPException(409, "the stored inputs were made for a different model")
        changed = change_temperature(features, request.temperature_change_c, config.features)
        before, after = (current.model.predict(table[names]) for table in (features, changed))
        return ScenarioResponse(
            date=request.date,
            temperature_change_c=request.temperature_change_c,
            model_version=current.version,
            average_change_mwh=round(float((after - before).mean()), 1),
            hours=[
                ScenarioHour(
                    time=time.tz_convert(config.timezone).to_pydatetime(),
                    forecast_mwh=round(float(normal), 1),
                    scenario_mwh=round(float(scenario), 1),
                )
                for time, normal, scenario in zip(features["time"], before, after, strict=True)
            ],
        )

    @app.get("/health")
    def check_health(response: Response) -> HealthResponse:
        """Tell whether the API can answer. Stored forecasts only need the database."""
        try:
            with open_store() as store:
                database = store.is_alive()
        except (psycopg.Error, PoolTimeout):
            database = False
        try:
            version = model.get().version
        except Exception:
            logger.exception("no model is available")
            version = None
        if not database:
            response.status_code = 503
        return HealthResponse(
            status="ok" if database else "unavailable", database=database, model_version=version
        )

    def load_model() -> RegisteredModel:
        try:
            return model.get()
        except Exception as error:
            logger.exception("no model is available")
            raise HTTPException(503, "no model is available") from error

    return app

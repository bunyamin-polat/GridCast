"""The web API: tomorrow's forecast, and "what if it is warmer?"."""

import datetime as dt
import logging
import threading
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import AbstractContextManager, asynccontextmanager
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from typing import Annotated, Any

import pandas as pd
import psycopg
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg_pool import PoolTimeout

from gridcast.adapters.forecast_store import ForecastStore
from gridcast.adapters.registry import RegisteredModel
from gridcast.config import Config
from gridcast.core.calendar import hours_in_days
from gridcast.core.features import change_temperature
from gridcast.serving.current_model import CurrentModel, NoModelError
from gridcast.serving.metrics import add_metrics
from gridcast.serving.recent_answers import RecentAnswers
from gridcast.serving.schemas import (
    Day,
    DayForecastResponse,
    HealthResponse,
    HistoryResponse,
    HourForecast,
    KnownHour,
    PerformanceResponse,
    RegionResponse,
    ScenarioHour,
    ScenarioRequest,
    ScenarioResponse,
)

logger = logging.getLogger(__name__)

# Takes the key of a region and opens the store with its forecasts.
OpenStore = Callable[[str], AbstractContextManager[ForecastStore]]

DEFAULT_REGION = "new_york"


@dataclass(frozen=True)
class RegionService:
    """What the API needs to answer questions about one region."""

    config: Config
    model: CurrentModel

    def model_in_use(self) -> tuple[str, dt.datetime] | None:
        """Version and local training time of the model in memory. This never loads a model."""
        model = self.model.loaded
        if model is None or model.trained_at is None:
            return None
        return model.version, model.trained_at.astimezone(self.config.timezone)


def create_app(
    regions: Mapping[str, RegionService],
    open_store: OpenStore,
    keep_answers_seconds: float,
    web_page: Path | None = None,
    start: Callable[[], None] = lambda: None,
    stop: Callable[[], None] = lambda: None,
) -> FastAPI:
    """Build the API. Database and models are passed in, so tests can replace them."""
    answers = RecentAnswers(keep_answers_seconds)
    models_were_tried = threading.Event()

    def load_all_models() -> None:
        for key, service in regions.items():
            try:
                service.model.get(wait=True)
            except NoModelError:  # stored forecasts work without a model
                logger.warning("no model is available for %s", key)
        models_were_tried.set()

    def database_works() -> bool:
        try:
            with open_store(DEFAULT_REGION) as store:
                return store.is_alive()
        except (psycopg.Error, PoolTimeout):
            return False

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        start()
        threading.Thread(target=load_all_models, daemon=True).start()
        yield
        stop()

    app = FastAPI(
        title="GridCast",
        description="Hourly electricity demand forecasts for tomorrow. "
        "Weather data by Open-Meteo.com (CC BY 4.0), "
        "demand data by NYISO (New York) and ewz / Stadt Zürich (Zurich, CC0).",
        lifespan=lifespan,
    )

    def read_models() -> dict[str, dict[str, str]]:
        found = {key: service.model_in_use() for key, service in regions.items()}
        return {
            key: {"version": model[0], "trained": model[1].date().isoformat()}
            for key, model in found.items()
            if model is not None
        }

    add_metrics(app, read_models)

    @app.exception_handler(psycopg.OperationalError)
    @app.exception_handler(PoolTimeout)
    def database_is_down(_: Request, error: Exception) -> JSONResponse:
        logger.error("database error: %s", error)
        return JSONResponse({"detail": "the database is not available"}, status_code=503)

    @app.exception_handler(psycopg.errors.UndefinedTable)
    def nothing_stored_yet(_: Request, __: Exception) -> JSONResponse:
        # A new database is empty until `make up` has created the tables and views.
        return JSONResponse({"detail": "no forecast has been stored yet"}, status_code=404)

    def find_region(key: str) -> RegionService:
        if key not in regions:
            raise HTTPException(404, f"unknown region {key}, choose from {', '.join(regions)}")
        return regions[key]

    def day_limits(day: dt.date, config: Config) -> tuple[dt.datetime, dt.datetime]:
        hours = hours_in_days(day, day, config.timezone)
        return hours[0].to_pydatetime(), (hours[-1] + pd.Timedelta(hours=1)).to_pydatetime()

    def known_hours(rows: list[dict[str, Any]], config: Config) -> list[KnownHour]:
        return [
            KnownHour(
                time=row["time"].astimezone(config.timezone),
                forecast_mwh=round(row["forecast_mwh"], 1),
                demand_mwh=row["demand_mwh"],
                calculated_later=row["calculated_later"],
            )
            for row in rows
        ]

    @app.get("/regions")
    def read_regions() -> list[RegionResponse]:
        """List the regions this API has forecasts for."""
        return [
            RegionResponse(
                key=key, name=service.config.region.name, timezone=service.config.timezone.key
            )
            for key, service in regions.items()
        ]

    @app.get("/forecast", response_model=DayForecastResponse)
    def read_forecast(
        date: Annotated[
            Day | None, Query(description="Local day in the region. Tomorrow when left out.")
        ] = None,
        region: str = DEFAULT_REGION,
    ) -> Response:
        """Return the stored forecast for one day."""
        service = find_region(region)
        config = service.config
        day = date or dt.datetime.now(config.timezone).date() + dt.timedelta(days=1)
        answer = answers.get((region, day))
        if answer is not None:
            return Response(answer, media_type="application/json")

        with open_store(region) as store:
            rows = store.read_rows(*day_limits(day, config))
        if not rows:
            raise HTTPException(404, f"there is no forecast for {day}")
        fallback = any(row["source"] == "fallback" for row in rows)
        version, in_use = rows[-1]["model_version"], service.model_in_use()
        body = DayForecastResponse(
            region=region,
            date=day,
            source="fallback" if fallback else "model",
            model_version=version,
            model_trained_at=in_use[1] if in_use and in_use[0] == version else None,
            issued_at=rows[-1]["issue_time"].astimezone(config.timezone),
            hours=[
                HourForecast(
                    time=row["time"].astimezone(config.timezone),
                    forecast_mwh=round(row["forecast_mwh"], 1),
                    temperature_c=row["temperature_c"],
                    low_mwh=row["low_mwh"] and round(row["low_mwh"], 1),
                    high_mwh=row["high_mwh"] and round(row["high_mwh"], 1),
                )
                for row in rows
            ],
        )
        answer = body.model_dump_json().encode()
        answers.save((region, day), answer)
        return Response(answer, media_type="application/json")

    @app.get("/performance", response_model=PerformanceResponse)
    def read_performance(region: str = DEFAULT_REGION) -> Response:
        """Tell how good the forecasts were on the last days with known demand."""
        config = find_region(region).config
        answer = answers.get((region, "performance"))
        if answer is not None:
            return Response(answer, media_type="application/json")

        today = dt.datetime.now(config.timezone).date()
        recent = day_limits(today - dt.timedelta(days=21), config)[0], day_limits(today, config)[1]
        with open_store(region) as store:
            errors = store.read_performance(days=14)
            average = store.read_average(*recent)
            if not errors["days"] or average is None:
                raise HTTPException(404, f"there is no known demand for {region} yet")
            last = errors["last_day"]
            week = day_limits(last - dt.timedelta(days=6), config)[0], day_limits(last, config)[1]
            hours = store.read_known_hours(*week)
        body = PerformanceResponse(
            region=region,
            recent_average_mwh=round(average, 1),
            first_day=errors["first_day"],
            last_day=last,
            error_mwh=round(errors["model_error"], 1),
            error_share=round(errors["model_share"], 4),
            simple_error_share=round(errors["naive_share"], 4),
            simple_weeks_back=ceil(config.features.safe_lag_hours / 168),
            last_week=known_hours(hours, config),
        )
        answer = body.model_dump_json().encode()
        answers.save((region, "performance"), answer)
        return Response(answer, media_type="application/json")

    @app.get("/history", response_model=HistoryResponse)
    def read_history(region: str = DEFAULT_REGION) -> Response:
        """Return forecast and real use for each hour of the last 28 days with known demand."""
        config = find_region(region).config
        answer = answers.get((region, "history"))
        if answer is not None:
            return Response(answer, media_type="application/json")

        with open_store(region) as store:
            known = store.read_performance(days=28)
            if not known["days"]:
                raise HTTPException(404, f"there is no known demand for {region} yet")
            start, end = (
                day_limits(known["first_day"], config)[0],
                day_limits(known["last_day"], config)[1],
            )
            hours = store.read_known_hours(start, end)
        body = HistoryResponse(region=region, hours=known_hours(hours, config))
        answer = body.model_dump_json().encode()
        answers.save((region, "history"), answer)
        return Response(answer, media_type="application/json")

    @app.post("/scenario")
    def ask_what_if(request: ScenarioRequest) -> ScenarioResponse:
        """Ask the model again for a day that is warmer or colder than forecast.

        Wind, clouds and sunlight stay the same. The water in the air too, but colder air can hold
        less of it.
        """
        service = find_region(request.region)
        config = service.config
        with open_store(request.region) as store:
            features = store.read_inputs(*day_limits(request.date, config))
        if features.empty:
            raise HTTPException(404, f"there are no model inputs for {request.date}")
        current = load_model(service)
        # The database does not keep the order of the features, and the model needs its own order.
        names = list(current.model.feature_names_in_)
        if not set(names) <= set(features.columns):
            raise HTTPException(409, "the stored inputs were made for a different model")
        changed = change_temperature(features, request.temperature_change_c, config.features)
        before, after = (current.model.predict(table[names]) for table in (features, changed))
        return ScenarioResponse(
            region=request.region,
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

    @app.get("/live")
    async def check_live() -> dict[str, str]:
        """Tell whether the program runs. It also answers when Postgres is down."""
        return {"status": "alive"}

    @app.get("/ready")
    def check_ready(response: Response) -> dict[str, str]:
        """Tell whether requests may come. A missing model is no reason to wait forever."""
        status = "starting" if not models_were_tried.is_set() else "ready"
        if status == "ready" and not database_works():
            status = "no database"
        if status != "ready":
            response.status_code = 503
        return {"status": status}

    @app.get("/health")
    def check_health(response: Response) -> HealthResponse:
        """Tell whether the API can answer. Stored forecasts only need the database."""
        database = database_works()
        models: dict[str, str | None] = {}
        for key, service in regions.items():
            try:
                models[key] = service.model.get().version
            except NoModelError:
                models[key] = None
        if not database:
            response.status_code = 503
        return HealthResponse(
            status="ok" if database else "unavailable", database=database, models=models
        )

    if web_page is not None:
        # Last, so that the addresses above always win.
        app.mount("/", StaticFiles(directory=web_page, html=True))

    def load_model(service: RegionService) -> RegisteredModel:
        try:
            return service.model.get()
        except NoModelError as error:
            raise HTTPException(503, str(error)) from error

    return app

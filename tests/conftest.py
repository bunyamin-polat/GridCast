"""A small made-up world, to run whole jobs without the network."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from gridcast.adapters.registry import CHALLENGER, WEATHER_TAG, Registry
from gridcast.config import (
    Config,
    Period,
    Split,
    WeatherChoice,
    load_config,
)
from gridcast.core.calendar import hours_in_days
from gridcast.jobs import forecasting, retraining, sources
from gridcast.jobs.data import run_data
from gridcast.training.backtest import TARGET, fit, select_inputs
from gridcast.training.dataset import load_dataset
from gridcast.training.models import model_from_config

CONFIGS = Path(__file__).parents[1] / "configs"
FIRST_DAY = date(2026, 2, 1)
SAVED_UNTIL = date(2026, 9, 30)  # what `make data` has stored
REFERENCE_ERROR = 100.0
SPLIT = Split(
    train=Period(start=date(2026, 3, 15), end=date(2026, 6, 30)),
    validation=Period(start=date(2026, 7, 1), end=date(2026, 7, 31)),
    test=Period(start=date(2026, 8, 1), end=SAVED_UNTIL),
)


@dataclass
class World:
    """Weather and demand for one region. Move `now` forward to live through the days."""

    config: Config
    now: datetime
    # From each of these days on, people use more electricity. A model that knows it is better.
    change_day: date = SAVED_UNTIL + timedelta(days=1)
    # Two days ahead, the weather service is always this many degrees too low.
    older_weather_is_colder_by: float = 0

    @property
    def registry(self) -> Registry:
        return Registry(self.config.registry)

    def temperature(self, hours: pd.DatetimeIndex) -> np.ndarray:
        """Every local day has its own temperature, so last week says little about today."""
        days = hours.tz_convert(self.config.timezone).strftime("%Y%m%d").astype(int)
        by_day = {day: np.random.default_rng(day).uniform(-10, 35) for day in set(days)}
        return np.array([by_day[day] for day in days])

    def demand(self, first: date, last: date) -> pd.DataFrame:
        hours = hours_in_days(first, last, self.config.timezone)
        limits = self.config.demand.plausible_mwh
        level = (limits.min + limits.max) / 2
        changed = hours >= pd.Timestamp(self.change_day, tz=self.config.timezone)
        total = level * (0.8 + 0.01 * np.abs(self.temperature(hours) - 15) + 0.15 * changed)
        table = pd.DataFrame({"time": hours, TARGET: total})
        zones = self.config.demand.zones
        return table.assign(**{f"{TARGET}_{zone}": total / len(zones) for zone in zones})

    def published_demand(self, first: date, last: date) -> pd.DataFrame:
        """Leave out what the source has not published yet. Zurich is a week late."""
        late = timedelta(days=self.config.features.safe_lag_hours // 24 - 2)
        table = self.demand(first, last)
        return table[table["time"] + timedelta(hours=2) <= self.now - late]

    def weather(self, hours: pd.DatetimeIndex, choice: WeatherChoice) -> pd.DataFrame:
        temperature = self.temperature(hours)
        if choice == "two_days_before":
            temperature = temperature - self.older_weather_is_colder_by
        table = pd.DataFrame(
            {
                "time": hours,
                "temperature_c": temperature,
                "dew_point_c": 5.0,
                "wind_speed_kmh": 5.0,
                "cloud_cover_pct": 50.0,
                "radiation_wm2": 100.0,
            }
        )
        for point in self.config.weather.other_points:
            table[f"temperature_c_{point}"] = temperature
            table[f"dew_point_c_{point}"] = 5.0
            table[f"radiation_wm2_{point}"] = 100.0
        return table

    def train_champion(self, before_there_was_a_choice: bool = False) -> str:
        """Train a model on the saved tables and put it in use.

        Models from before there was a choice of weather only know the older forecasts, and have no
        tag that says so.
        """
        config, tags = self.config, {"trained_until": SAVED_UNTIL.isoformat()}
        if before_there_was_a_choice:
            config = config.with_weather("two_days_before")
        else:
            tags[WEATHER_TAG] = config.weather.forecasts
        dataset = load_dataset(config, config.split.train.start, SAVED_UNTIL)
        model = fit(model_from_config(self.config), dataset)
        version = self.registry.record(
            parameters={},
            metrics={"test_mae_all": REFERENCE_ERROR},
            tags=tags,
            files=[],
            model=model,
            example=select_inputs(model, dataset).head(5),
            alias=CHALLENGER,
        )
        self.registry.promote()
        return str(version)


@pytest.fixture
def make_world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[str, date], World]:
    """Return a function that builds the world of one region, on the given day at noon."""
    monkeypatch.chdir(tmp_path)  # MLflow writes the model files here
    monkeypatch.setenv("CODE_VERSION", "test")
    # MLflow starts a new Python for each model to find out which packages it needs. That takes
    # most of the time and says nothing about our jobs. test_registry.py does it for real.
    monkeypatch.setattr("mlflow.models.infer_pip_requirements", lambda *_, fallback: fallback)

    def make(region: str, day: date, older_weather_is_colder_by: float = 0) -> World:
        base = load_config(region, CONFIGS)
        saved = Period(start=FIRST_DAY, end=SAVED_UNTIL)
        folders = {name: tmp_path / name for name in ("raw", "interim", "reports", "models")}
        config = base.model_copy(
            update={
                "split": SPLIT,
                "backtest": base.backtest.model_copy(
                    update={
                        "earlier_block_starts": (date(2026, 5, 1), date(2026, 6, 1)),
                        "block_starts": (SPLIT.validation.start,),
                    }
                ),
                "demand": base.demand.model_copy(update={"period": saved}),
                "weather": base.weather.model_copy(
                    update={"period": saved, "complete_from": FIRST_DAY}
                ),
                "paths": base.paths.model_copy(update=folders),
                "models": base.models.model_copy(
                    update={
                        "final": "xgboost",
                        "parameters": {"xgboost": {"n_estimators": 60, "max_depth": 3}},
                    }
                ),
                "registry": base.registry.model_copy(
                    update={"tracking_uri": f"sqlite:///{tmp_path}/mlflow.db"}
                ),
            }
        )
        world = World(
            config,
            datetime.combine(day, time(12), tzinfo=config.timezone),
            older_weather_is_colder_by=older_weather_is_colder_by,
        )

        monkeypatch.setattr(
            sources,
            "_read_source",
            lambda _client, _config, first, last, allow_saved: (  # noqa: ARG005
                world.published_demand(first, last),
                None,
            ),
        )
        monkeypatch.setattr(sources, "_download_points", lambda *_: {})
        monkeypatch.setattr(
            sources,
            "_read_points",
            lambda _paths, config, hours, complete_from: world.weather(  # noqa: ARG005
                hours, config.weather.forecasts
            ),
        )
        for module in (forecasting, retraining):
            monkeypatch.setattr(module, "today", lambda _: world.now.date())
        monkeypatch.setattr(forecasting, "now", lambda _: world.now)
        run_data(config)
        return world

    return make

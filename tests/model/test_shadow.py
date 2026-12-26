from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pandas as pd
import pytest

from gridcast.adapters.registry import RegisteredModel
from gridcast.config import Config, load_config
from gridcast.inference.batch import DayForecast
from gridcast.jobs import forecasting

NEWEST = load_config("new_york", Path(__file__).parents[2] / "configs")
# The model in use was trained with the older weather.
CONFIG = NEWEST.with_weather("two_days_before")
DAY = date(2026, 12, 27)
DEMAND = pd.DataFrame()  # only needed when the shadow gets inputs of its own
HOURS = pd.date_range("2026-12-27 05:00", periods=24, freq="h", tz="UTC", unit="us", name="time")
REAL = DayForecast(
    issue_time=pd.Timestamp("2026-12-26 15:00", tz="UTC"),
    values=pd.Series(16_000.0, index=HOURS),
    model_version="6",
    source="model",
    features=pd.DataFrame({"time": HOURS, "temperature_c": 5.0, "other": 1.0}),
)


class Shadow:
    feature_names_in_ = ("temperature_c",)

    def __init__(self, answer: float) -> None:
        self._answer = answer

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        assert tuple(features) == self.feature_names_in_
        return np.full(len(features), self._answer)


@pytest.fixture
def saved(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    rows: list[tuple[Any, ...]] = []

    @contextmanager
    def open_store(*_: object, **__: object) -> Iterator[SimpleNamespace]:
        yield SimpleNamespace(save_shadow=lambda *row: rows.append(row))

    monkeypatch.setattr(forecasting, "open_store", open_store)
    return rows


def use_registry(
    monkeypatch: pytest.MonkeyPatch, model: Shadow | None, tags: dict[str, str] | None = None
) -> None:
    registry = SimpleNamespace(
        find=lambda _: None if model is None else "7",
        load=lambda _: RegisteredModel("7", tags or {}, model),
    )
    monkeypatch.setattr(forecasting, "Registry", lambda _: registry)


def test_the_shadow_forecasts_the_same_day_with_the_same_inputs(
    monkeypatch: pytest.MonkeyPatch, saved: list[tuple[Any, ...]]
) -> None:
    use_registry(monkeypatch, Shadow(17_000))

    forecasting.forecast_in_background(CONFIG, DAY, DEMAND, REAL)

    [(values, issue_time, version)] = saved
    assert values.eq(17_000).all()
    assert values.index.equals(HOURS)
    assert (issue_time, version) == (REAL.issue_time.to_pydatetime(), "7")


def test_a_shadow_that_was_trained_with_other_weather_gets_its_own(
    monkeypatch: pytest.MonkeyPatch, saved: list[tuple[Any, ...]]
) -> None:
    class Thermometer(Shadow):
        def predict(self, features: pd.DataFrame) -> np.ndarray:
            return 15_000 + features["temperature_c"].to_numpy()

    def load_weather(_: object, config: Config, first: date, last: date) -> str:
        assert (config.weather.forecasts, first, last) == ("newest", DAY, DAY)
        return "the newest weather"

    def build_inputs(day: date, _: pd.DataFrame, weather: str, config: Config) -> pd.DataFrame:
        assert (day, weather, config.weather.forecasts) == (DAY, "the newest weather", "newest")
        return pd.DataFrame({"time": HOURS, "temperature_c": 9.0})

    monkeypatch.setattr(forecasting, "load_recent_weather", load_weather)
    monkeypatch.setattr(forecasting, "build_inputs", build_inputs)
    use_registry(monkeypatch, Thermometer(0), {"weather": "newest"})

    forecasting.forecast_in_background(CONFIG, DAY, DEMAND, REAL)

    [(values, _, _)] = saved
    assert values.eq(15_009).all()  # the model in use saw 5 degrees


def test_without_a_shadow_nothing_happens(
    monkeypatch: pytest.MonkeyPatch, saved: list[tuple[Any, ...]]
) -> None:
    use_registry(monkeypatch, None)

    forecasting.forecast_in_background(CONFIG, DAY, DEMAND, REAL)

    assert saved == []


def test_a_broken_shadow_does_not_stop_the_daily_job(
    monkeypatch: pytest.MonkeyPatch,
    saved: list[tuple[Any, ...]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    use_registry(monkeypatch, Shadow(-1))  # an impossible forecast

    forecasting.forecast_in_background(CONFIG, DAY, DEMAND, REAL)

    assert saved == []
    assert "the real forecast is not affected" in caplog.text

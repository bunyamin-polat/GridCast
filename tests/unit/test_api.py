import datetime as dt
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd
import psycopg
import pytest
from fastapi.testclient import TestClient

from gridcast.adapters.registry import RegisteredModel
from gridcast.config import load_config
from gridcast.core.calendar import forecast_time, hours_in_days
from gridcast.serving.app import RegionService, create_app
from gridcast.serving.current_model import CurrentModel, NoModelError
from gridcast.serving.recent_answers import RecentAnswers

CONFIG = load_config("new_york", Path(__file__).parents[2] / "configs")
DAY = dt.date(2025, 11, 2)  # the clocks go back: 25 hours
HOURS = hours_in_days(DAY, DAY, CONFIG.timezone)
TRAINED = dt.datetime(2025, 10, 31, 2, 30, tzinfo=dt.UTC)


class FakeStore:
    """Holds one day, the way the database would."""

    def __init__(self, fallback_hours: int = 0) -> None:
        self.fallback_hours = fallback_hours

    def read_rows(self, start: dt.datetime, end: dt.datetime) -> list[dict[str, Any]]:
        return [
            {
                "time": time.to_pydatetime(),
                "forecast_mwh": 15_000.04 + number,
                "source": "fallback" if number < self.fallback_hours else "model",
                "model_version": "3",
                "temperature_c": 4.5,
                "low_mwh": 14_000.04 if number else None,
                "high_mwh": 16_000.0 if number else None,
                "issue_time": forecast_time(DAY, CONFIG.timezone).to_pydatetime(),
            }
            for number, time in enumerate(HOURS)
            if start <= time < end
        ]

    def read_inputs(self, start: dt.datetime, end: dt.datetime) -> pd.DataFrame:
        time = HOURS[(start <= HOURS) & (end > HOURS)]
        return pd.DataFrame(
            {
                "time": time,
                "temperature_c": 16.0,
                "temperature_mean_24h": 16.0,
                "heating_degrees": 0.0,
                "cooling_degrees": 0.0,
            }
        )

    def read_performance(self, days: int) -> dict[str, Any]:
        return {
            "days": days,
            "first_day": DAY - dt.timedelta(days=days - 1),
            "last_day": DAY,
            "model_error": 410.04,
            "model_share": 0.0241234,
            "naive_share": 0.05,
        }

    def read_average(self, start: dt.datetime, end: dt.datetime) -> float | None:
        return 16_000.0

    def read_known_hours(self, start: dt.datetime, end: dt.datetime) -> list[dict[str, Any]]:
        # The clocks go back on the last day, so there is one hour more.
        assert end - start in (dt.timedelta(days=7, hours=1), dt.timedelta(days=28, hours=1))
        hour = {"time": start, "forecast_mwh": 15_000.0, "demand_mwh": None}
        return [hour | {"calculated_later": True}]

    def is_alive(self) -> bool:
        return True


class EmptyStore(FakeStore):
    def read_performance(self, days: int) -> dict[str, Any]:
        return {"days": 0}

    def read_rows(self, start: dt.datetime, end: dt.datetime) -> list[dict[str, Any]]:
        return []


class CoolingModel:
    """1,000 MWh more for every degree above 17 °C. Like XGBoost, it insists on the order."""

    feature_names_in_ = ("cooling_degrees", "temperature_c")

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        assert tuple(features) == self.feature_names_in_
        return 15_000 + 1_000 * features["cooling_degrees"].to_numpy()


def make_client(
    store: FakeStore | Exception,
    model: Any = None,  # noqa: ANN401
    web_page: Path | None = None,
    version: str = "3",
) -> TestClient:
    @contextmanager
    def open_store(region: str) -> Iterator[FakeStore]:
        if isinstance(store, Exception):
            raise store
        # Only New York has forecasts. The other region is empty.
        yield store if region == "new_york" else EmptyStore()

    def load() -> RegisteredModel:
        if model is None:
            raise ConnectionError("MLflow is down")
        return RegisteredModel(version, {}, model, TRAINED)

    service = RegionService(CONFIG, CurrentModel(load, refresh_seconds=60))
    regions = {"new_york": service, "elsewhere": service}
    return TestClient(create_app(regions, open_store, 30, web_page))


def test_forecast_has_every_hour_in_local_time() -> None:
    answer = make_client(FakeStore()).get("/forecast", params={"date": "2025-11-02"}).json()

    assert len(answer["hours"]) == 25
    # 01:00 comes twice on this day. The offset shows which one is which.
    assert answer["hours"][1]["time"] == "2025-11-02T01:00:00-04:00"
    assert answer["hours"][2]["time"] == "2025-11-02T01:00:00-05:00"
    assert answer["hours"][0]["forecast_mwh"] == 15_000.0
    # An old forecast has no range.
    assert (answer["hours"][0]["low_mwh"], answer["hours"][1]["low_mwh"]) == (None, 14_000.0)
    assert answer["issued_at"] == "2025-11-01T10:00:00-04:00"
    assert (answer["source"], answer["model_version"]) == ("model", "3")


def test_forecast_says_when_its_model_was_trained() -> None:
    client = make_client(FakeStore(), CoolingModel())
    params = {"date": "2025-11-02"}
    client.get("/health")  # loads the model

    # It was still the evening before in New York.
    answer = client.get("/forecast", params=params).json()
    assert answer["model_trained_at"] == "2025-10-30T22:30:00-04:00"


def test_training_time_of_another_model_is_never_shown() -> None:
    """After a new model was promoted, older days still have forecasts of the one before."""
    client = make_client(FakeStore(), CoolingModel(), version="4")
    client.get("/health")

    answer = client.get("/forecast", params={"date": "2025-11-02"}).json()

    assert (answer["model_version"], answer["model_trained_at"]) == ("3", None)


def test_forecast_never_loads_a_model() -> None:
    """Loading takes long when MLflow is down, and the forecast itself is in the database."""
    client = make_client(FakeStore(), CoolingModel())

    answer = client.get("/forecast", params={"date": "2025-11-02"})

    assert (answer.status_code, answer.json()["model_trained_at"]) == (200, None)


def test_one_fallback_hour_is_enough_to_say_so() -> None:
    client = make_client(FakeStore(fallback_hours=1))

    assert client.get("/forecast", params={"date": "2025-11-02"}).json()["source"] == "fallback"


def test_day_without_a_forecast_is_not_found() -> None:
    client = make_client(FakeStore(), CoolingModel())

    # Without a date it is tomorrow, and the store has nothing for that day.
    assert client.get("/forecast").status_code == 404
    scenario = {"date": "2030-01-01", "temperature_change_c": 5}
    assert client.post("/scenario", json=scenario).status_code == 404


@pytest.mark.parametrize("day", ["0001-01-01", "9999-12-31"])
def test_impossible_days_are_rejected(day: str) -> None:
    client = make_client(FakeStore(), CoolingModel())

    assert client.get("/forecast", params={"date": day}).status_code == 422
    scenario = {"date": day, "temperature_change_c": 5}
    assert client.post("/scenario", json=scenario).status_code == 422


def test_scenario_asks_the_model_again() -> None:
    client = make_client(FakeStore(), CoolingModel())

    answer = client.post("/scenario", json={"date": "2025-11-02", "temperature_change_c": 5}).json()

    # From 16 to 21 °C is 4 degrees above 17 °C.
    assert answer["average_change_mwh"] == 4_000
    assert answer["hours"][0]["forecast_mwh"] == 15_000
    assert answer["hours"][0]["scenario_mwh"] == 19_000


def test_inputs_made_for_another_model_are_refused() -> None:
    model = CoolingModel()
    model.feature_names_in_ = ("cooling_degrees", "a_new_feature")
    scenario = {"date": "2025-11-02", "temperature_change_c": 5}

    assert make_client(FakeStore(), model).post("/scenario", json=scenario).status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"date": "2025-11-02", "temperature_change_c": 40},
        {"date": "2025-11-02", "temperature_change_c": 5, "wind": 3},
        {"date": "tomorrow", "temperature_change_c": 5},
    ],
    ids=["too warm", "unknown field", "not a date"],
)
def test_bad_scenarios_are_rejected(body: dict[str, Any]) -> None:
    assert make_client(FakeStore(), CoolingModel()).post("/scenario", json=body).status_code == 422


def test_forecast_still_works_without_a_model() -> None:
    client = make_client(FakeStore(), model=None)

    assert client.get("/forecast", params={"date": "2025-11-02"}).status_code == 200
    scenario = {"date": "2025-11-02", "temperature_change_c": 5}
    assert client.post("/scenario", json=scenario).status_code == 503
    assert client.get("/health").json() == {
        "status": "ok",
        "database": True,
        "models": {"new_york": None, "elsewhere": None},
    }


def test_database_problem_is_a_clear_error() -> None:
    client = make_client(psycopg.OperationalError("secret host name"), CoolingModel())

    answer = client.get("/forecast", params={"date": "2025-11-02"})

    assert answer.status_code == 503
    assert answer.json() == {"detail": "the database is not available"}
    assert client.get("/health").status_code == 503


def test_empty_database_is_not_an_error() -> None:
    client = make_client(psycopg.errors.UndefinedTable("forecasts"), CoolingModel())

    answer = client.get("/forecast")

    assert (answer.status_code, answer.json()["detail"]) == (404, "no forecast has been stored yet")


def test_new_model_is_used_after_the_refresh_time() -> None:
    now = [0.0]
    versions = iter(["1", "2"])

    def load() -> RegisteredModel:
        # After version 2, loading fails: MLflow is down.
        return RegisteredModel(next(versions), {}, None)

    model = CurrentModel(load, refresh_seconds=60, clock=lambda: now[0])

    seen = []
    for moment in (0, 59, 61, 200):
        now[0] = moment
        seen.append(model.get().version)

    assert seen == ["1", "1", "2", "2"]


def test_requests_never_wait_for_a_model_that_somebody_else_loads() -> None:
    """All requests share the same threads. Waiting ones would also stop `/forecast`."""
    loading, may_go_on = threading.Event(), threading.Event()

    def load() -> RegisteredModel:
        loading.set()
        may_go_on.wait(timeout=10)
        return RegisteredModel("1", {}, None)

    model = CurrentModel(load, refresh_seconds=60)
    first = threading.Thread(target=model.get)
    first.start()
    loading.wait(timeout=10)

    with pytest.raises(NoModelError):
        model.get()

    may_go_on.set()
    first.join()
    assert model.get().version == "1"


def test_a_failed_load_is_not_repeated_for_every_request() -> None:
    now, tries = [0.0], []

    def load() -> RegisteredModel:
        tries.append(now[0])
        if now[0] < 61:
            raise ConnectionError("MLflow is down")
        return RegisteredModel("1", {}, None)

    model = CurrentModel(load, refresh_seconds=60, clock=lambda: now[0])

    for moment in (0, 1, 59):
        now[0] = moment
        with pytest.raises(NoModelError):
            model.get()
    assert tries == [0]

    now[0] = 61
    assert model.get().version == "1"


def test_answers_are_kept_for_a_short_time() -> None:
    now = [100.0]
    answers = RecentAnswers(keep_seconds=30, max_answers=2, clock=lambda: now[0])
    answers.save("monday", b"old")

    now[0] = 129
    assert answers.get("monday") == b"old"
    assert answers.get("tuesday") is None
    now[0] = 130
    assert answers.get("monday") is None

    for day in ("a", "b", "c"):
        answers.save(day, b"")
    assert len(answers._answers) <= 2


def test_second_request_does_not_need_the_database() -> None:
    store = FakeStore()
    client = make_client(store)
    first = client.get("/forecast", params={"date": "2025-11-02"})

    store.read_rows = None  # any use of the database now fails

    assert client.get("/forecast", params={"date": "2025-11-02"}).json() == first.json()


def test_regions_do_not_mix() -> None:
    client = make_client(FakeStore())
    day = {"date": "2025-11-02"}

    # The first answer is kept in memory. It must not be used for another region.
    assert client.get("/forecast", params=day | {"region": "new_york"}).status_code == 200
    assert client.get("/forecast", params=day | {"region": "elsewhere"}).status_code == 404
    unknown = client.get("/forecast", params=day | {"region": "atlantis"})
    assert unknown.json()["detail"] == "unknown region atlantis, choose from new_york, elsewhere"
    assert [region["key"] for region in client.get("/regions").json()] == ["new_york", "elsewhere"]


def test_metrics_name_the_model_in_use() -> None:
    client = make_client(FakeStore(), CoolingModel())
    assert "gridcast_model_info{" not in client.get("/metrics").text

    client.get("/health")  # loads the model

    # The local day of the training, the same as on the web page.
    lines = client.get("/metrics").text.splitlines()
    assert 'gridcast_model_info{region="new_york",trained="2025-10-30",version="3"} 1.0' in lines


def test_metrics_count_answers_by_path_and_status() -> None:
    client = make_client(FakeStore())
    client.get("/forecast", params={"date": "2025-11-02"})
    client.get("/forecast", params={"date": "2030-01-01"})
    client.get("/health")
    client.get("/secret-1")
    client.get("/secret-2")

    text = client.get("/metrics").text

    count = "gridcast_request_duration_seconds_count"
    assert f'{count}{{path="/forecast",status="200"}} 1.0' in text
    assert f'{count}{{path="/forecast",status="404"}} 1.0' in text
    assert f'{count}{{path="unknown",status="404"}} 2.0' in text
    assert "secret" not in text
    assert "/health" not in text


def test_performance_of_the_last_known_days() -> None:
    client = make_client(FakeStore())

    answer = client.get("/performance").json()

    assert (answer["first_day"], answer["last_day"]) == ("2025-10-20", "2025-11-02")
    assert (answer["error_share"], answer["simple_error_share"]) == (0.0241, 0.05)
    assert answer["simple_weeks_back"] == 1
    assert answer["last_week"][0]["demand_mwh"] is None
    assert client.get("/performance", params={"region": "elsewhere"}).status_code == 404


def test_history_has_forecast_and_real_use() -> None:
    client = make_client(FakeStore())

    answer = client.get("/history").json()

    assert answer["region"] == "new_york"
    # 28 days end on 2 November, so the first one is 6 October.
    assert answer["hours"] == [
        {
            "time": "2025-10-06T00:00:00-04:00",
            "forecast_mwh": 15_000.0,
            "demand_mwh": None,
            "calculated_later": True,
        }
    ]
    assert client.get("/history", params={"region": "zurich"}).status_code == 404


def test_the_program_is_alive_without_a_database() -> None:
    """Otherwise a cluster would restart every pod when Postgres is down."""
    client = make_client(psycopg.OperationalError("down"))

    assert client.get("/live").json() == {"status": "alive"}
    assert client.get("/health").status_code == 503


def test_requests_only_come_after_the_models_were_tried() -> None:
    client = make_client(FakeStore(), CoolingModel())
    assert client.get("/ready").json() == {"status": "starting"}  # the app has not started yet

    with client:
        assert wait_for_ready(client).json() == {"status": "ready"}


def test_ready_without_a_model_but_not_without_a_database() -> None:
    with make_client(FakeStore()) as client:  # MLflow is down
        assert wait_for_ready(client).status_code == 200
    with make_client(psycopg.OperationalError("down"), CoolingModel()) as client:
        answer = wait_for_ready(client)
        assert (answer.status_code, answer.json()) == (503, {"status": "no database"})


def wait_for_ready(client: TestClient) -> httpx.Response:
    """The models are loaded in the background, so it can take a moment."""
    for _ in range(100):
        answer = client.get("/ready")
        if answer.json() != {"status": "starting"}:
            return answer
        time.sleep(0.02)
    raise TimeoutError


def test_web_page_is_served_next_to_the_api(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>GridCast</h1>")
    client = make_client(FakeStore(), web_page=tmp_path)

    assert client.get("/").text == "<h1>GridCast</h1>"
    assert client.get("/regions").json()[0]["key"] == "new_york"
    assert client.get("/nothing-here").status_code == 404

import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from mlflow.exceptions import MlflowException

from gridcast.adapters.registry import CHALLENGER, CHAMPION, SHADOW, Registry, RegistrySettings
from gridcast.training.models import make_model

FEATURES = pd.DataFrame(
    {
        "hour": np.arange(48) % 24,
        "day_of_week": 1,
        "month": 1,
        "is_holiday": 0,
        "temperature_c": np.arange(48.0) - 10,
        "temperature_mean_24h": np.arange(48.0) - 10,
        "demand_lag_168h": np.arange(48.0),
        "demand_mean_168h": 20.0,
        # A region with a single zone, for the model that forecasts zones.
        "dew_point_c": 5.0,
        "radiation_wm2": 0.0,
        "demand_lag_168h_city": np.arange(48.0),
        "demand_mean_168h_city": 20.0,
    }
)
LIMITS = {"heating_below_c": 12, "cooling_above_c": 17}
PARAMETERS = {"two_step": LIMITS, "zones": LIMITS | {"zones": ("city",)}}
TARGET = FEATURES["demand_lag_168h"] * 2


@pytest.fixture
def registry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Registry:
    monkeypatch.chdir(tmp_path)  # MLflow writes the model files here
    settings = RegistrySettings(
        tracking_uri=f"sqlite:///{tmp_path}/mlflow.db", experiment="test", model_name="test"
    )
    return Registry(settings)


def record(
    registry: Registry, tmp_path: Path, name: str | None, alias: str = CHALLENGER
) -> str | None:
    report = tmp_path / "report.csv"
    report.write_text("mae\n1\n")
    model = None
    if name:
        target = TARGET.to_frame() if name == "zones" else TARGET
        model = make_model(name, PARAMETERS.get(name, {}), seed=1).fit(FEATURES, target)
    return registry.record(
        parameters={"model": name},
        metrics={"test_mae_all": 1.0},
        tags={"code": "abc"},
        files=[report],
        model=model,
        example=FEATURES.head(5),
        alias=alias,
    )


def test_promote_and_roll_back(registry: Registry, tmp_path: Path) -> None:
    with pytest.raises(LookupError, match="no challenger"):
        registry.promote()

    # A run without a model, because it failed the gate, leaves no challenger.
    assert record(registry, tmp_path, None) is None
    assert registry.find(CHALLENGER) is None

    first = record(registry, tmp_path, "xgboost")
    assert (registry.find(CHALLENGER), registry.find(CHAMPION)) == (first, None)
    assert registry.promote() == (first, None)
    assert (registry.find(CHALLENGER), registry.find(CHAMPION)) == (None, first)

    second = record(registry, tmp_path, "ridge")
    assert registry.find(CHAMPION) == first  # a new model never replaces the champion by itself
    assert registry.promote() == (second, first)
    assert registry.roll_back() == (first, second)

    loaded = registry.load(CHAMPION)
    expected = make_model("xgboost", {}, seed=1).fit(FEATURES, TARGET).predict(FEATURES)
    assert (loaded.version, loaded.tags["code"]) == (first, "abc")
    np.testing.assert_allclose(loaded.model.predict(FEATURES), expected)


@pytest.mark.parametrize("name", ["xgboost", "two_step", "zones"])
def test_champion_is_loaded_from_the_saved_copy_when_the_server_is_down(
    registry: Registry, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    folder = tmp_path / "models"
    with pytest.raises(MlflowException):
        registry.load_champion(folder)  # no champion and no copy yet

    record(registry, tmp_path, name)
    registry.promote()
    champion = registry.load_champion(folder)

    # A real address where nothing answers. Replacing single functions hid a bug here before.
    monkeypatch.setenv("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "0")
    offline = Registry(
        RegistrySettings(tracking_uri="http://localhost:1", experiment="test", model_name="test")
    )
    saved = offline.load_champion(folder)

    assert (saved.version, saved.tags) == (champion.version, champion.tags)
    assert saved.trained_at == champion.trained_at
    assert dt.timedelta(0) <= dt.datetime.now(dt.UTC) - champion.trained_at < dt.timedelta(hours=1)

    # A copy that was saved before the time was part of it.
    note = folder / "champion.json"
    note.write_text(json.dumps({"version": saved.version, "tags": saved.tags}))
    assert offline.load_champion(folder).trained_at is None

    np.testing.assert_array_equal(saved.model.predict(FEATURES), champion.model.predict(FEATURES))
    # The API and the daily forecast choose the inputs with these names.
    names = list(saved.model.feature_names_in_)
    assert names == list(champion.model.feature_names_in_)
    assert set(names) <= set(FEATURES)


def test_a_shadow_never_waits_for_promotion(registry: Registry, tmp_path: Path) -> None:
    version = record(registry, tmp_path, "xgboost", alias=SHADOW)

    assert registry.find(SHADOW) == version
    assert registry.find(CHALLENGER) is None
    with pytest.raises(LookupError, match="no challenger"):
        registry.promote()

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from gridcast.adapters.registry import RegisteredModel
from gridcast.config import load_config
from gridcast.core.drift import find_unseen_values
from gridcast.jobs import forecasting

TRAINING = pd.DataFrame(
    {"hour": [0, 1], "temperature_c": [-5.0, 36.0], "demand_lag_48h": [12_000.0, 31_000.0]}
)


def test_values_outside_the_training_data_are_found() -> None:
    current = pd.DataFrame(
        {
            "hour": [22, 23],  # a label, so it is not checked
            "temperature_c": [37.0, 39.5],
            "demand_lag_48h": [11_000.0, None],
        }
    )

    unseen = find_unseen_values(TRAINING, current).set_index("feature")

    assert unseen.loc["temperature_c"].tolist() == [2, 39.5, 36.0]
    assert unseen.loc["demand_lag_48h"].tolist() == [1, 11_000.0, 12_000.0]
    assert "hour" not in unseen.index


def test_normal_and_new_inputs_are_not_reported() -> None:
    assert find_unseen_values(TRAINING, TRAINING.assign(brand_new=1e9)).empty


def test_only_the_inputs_of_the_model_in_use_are_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    training = pd.DataFrame({"temperature_c": [0.0, 35.0], "demand_lag_48h_buffalo": [1.0, 2.0]})
    today = pd.DataFrame({"temperature_c": [40.0], "demand_lag_48h_buffalo": [9.0]})
    model = SimpleNamespace(feature_names_in_=["temperature_c"])  # knows no zones
    saved: list[pd.DataFrame] = []

    @contextmanager
    def open_store(*_: object, **__: object) -> Iterator[SimpleNamespace]:
        yield SimpleNamespace(save_unseen=lambda _, unseen: saved.append(unseen))

    monkeypatch.setattr(forecasting, "load_dataset", lambda *_: training)
    monkeypatch.setattr(forecasting, "open_store", open_store)
    config = load_config("new_york", Path(__file__).parents[2] / "configs")

    champion = RegisteredModel("1", {}, model)
    forecasting.check_for_unseen_inputs(champion, config, date(2026, 7, 1), today)

    assert saved[0]["feature"].tolist() == ["temperature_c"]

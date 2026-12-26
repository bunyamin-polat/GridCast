from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from gridcast.config import Config, load_config
from gridcast.training.backtest import feature_columns, fit, predict
from gridcast.training.models import make_model, model_from_config

CONFIGS = Path(__file__).parents[2] / "configs"
ZONES = ("buffalo", "new_york_city")
PARAMETERS = {
    "n_estimators": 200,
    "max_depth": 4,
    "learning_rate": 0.1,
    "zones": ZONES,
    "heating_below_c": 12,
    "cooling_above_c": 17,
}


def make_dataset(rows: int = 2_400) -> pd.DataFrame:
    """Two zones. Cold matters in Buffalo, heat matters in New York City."""
    random = np.random.default_rng(0)
    city, buffalo = random.uniform(-10, 35, rows), random.uniform(-20, 30, rows)
    use = {
        "buffalo": 1_500 + 20 * (12 - buffalo).clip(min=0),
        "new_york_city": 5_000 + 150 * (city - 17).clip(min=0),
    }
    table = pd.DataFrame(
        {
            "time": pd.date_range("2025-01-01", periods=rows, freq="h", tz="UTC", unit="us"),
            "hour": np.arange(rows) % 24,
            "day_of_week": np.arange(rows) // 24 % 7,
            "month": 1,
            "is_holiday": 0,
            "wind_speed_kmh": 5.0,
            "cloud_cover_pct": 50.0,
        }
    )
    for suffix, temperature in (("", city), ("_buffalo", buffalo)):
        table[f"temperature_c{suffix}"] = temperature
        table[f"temperature_mean_24h{suffix}"] = temperature
        table[f"dew_point_c{suffix}"] = 5.0
        table[f"radiation_wm2{suffix}"] = 100.0
    for zone, demand in use.items():
        table[f"demand_lag_48h_{zone}"] = demand.mean()
        table[f"demand_mean_168h_{zone}"] = demand.mean()
        table[f"demand_mwh_{zone}"] = demand
    table["demand_lag_48h"] = 7_000.0
    return table.assign(demand_mwh=sum(use.values()))


def test_every_zone_follows_its_own_weather() -> None:
    dataset = make_dataset()
    model = fit(make_model("zones", PARAMETERS, seed=1), dataset)

    zones = model.predict_zones(dataset)

    for zone in ZONES:
        actual = dataset[f"demand_mwh_{zone}"]
        assert (zones[zone] - actual).abs().mean() < 0.01 * actual.mean()
    np.testing.assert_allclose(predict(model, dataset), zones.sum(axis="columns"))


def test_only_the_heat_in_the_city_raises_its_demand() -> None:
    dataset = make_dataset()
    model = fit(make_model("zones", PARAMETERS, seed=1), dataset)
    summer = dataset[dataset["temperature_c"] > 25]

    hotter = summer.assign(
        temperature_c=summer["temperature_c"] + 15,
        temperature_mean_24h=summer["temperature_mean_24h"] + 15,
    )
    change = (model.predict_zones(hotter) - model.predict_zones(summer)).mean()

    # 15 degrees more go far beyond the training data. The linear rule still rises.
    assert change["new_york_city"] == pytest.approx(15 * 150, rel=0.1)
    assert change["buffalo"] == 0


def test_actual_demand_and_the_total_are_not_among_the_inputs() -> None:
    dataset = make_dataset()

    names = set(fit(make_model("zones", PARAMETERS, seed=1), dataset).feature_names_in_)

    assert not [name for name in names if name.startswith("demand_mwh")]
    assert "demand_lag_48h" not in names  # only the values of the zones
    # Everything else is used, and other models do not see the zones.
    assert names == set(feature_columns(dataset, with_zones=True)) - {"demand_lag_48h"}
    assert "demand_lag_48h_buffalo" not in feature_columns(dataset)


def test_new_york_forecasts_its_zones() -> None:
    model = model_from_config(load_config("new_york", CONFIGS), "zones")

    assert len(model.zones) == 11
    assert model.trees.get_params()["max_depth"] == 7
    assert model.trees.get_params()["learning_rate"] == 0.02  # the same as for xgboost


def test_a_region_without_zones_cannot_choose_the_zone_model() -> None:
    config = load_config("zurich", CONFIGS)
    settings = config.model_dump()
    settings["models"]["final"] = "zones"

    with pytest.raises(ValueError, match="no zones"):
        Config.model_validate(settings)

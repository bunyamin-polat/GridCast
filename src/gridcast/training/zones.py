"""One model that forecasts every zone of a region and adds them up."""

import re
from typing import Self

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin, clone
from sklearn.linear_model import Ridge
from xgboost import XGBRegressor

from gridcast.core.features import AVERAGE_TEMPERATURE, RADIATION, TEMPERATURE
from gridcast.training.two_step import USUAL_LEVEL, linear_inputs

# Every zone has its own values for these. The other weather comes from the main point.
OWN_WEATHER = (TEMPERATURE, "dew_point_c", RADIATION, AVERAGE_TEMPERATURE)
# Never "demand_mwh": that is the actual demand, the answer we look for.
PAST_DEMAND = ("demand_lag_", "demand_mean_")
SHARED = re.compile(r"^(hour|day_of_week|month|is_[a-z]+|wind_speed_kmh|cloud_cover_pct)$")


class ZoneModel(RegressorMixin, BaseEstimator):
    """Works in two steps, like `TwoStepModel`, but for all zones at once.

    Each zone has its own linear rule, because a cold day means something else in Buffalo than in
    New York City. One XGBoost learns the errors of all rules, with the zone as a label, so the
    zones can learn from each other.

    MLflow stores the name and place of this class together with the model. After a move or a
    rename, older versions can no longer be loaded.
    """

    def __init__(
        self,
        trees: XGBRegressor,
        zones: tuple[str, ...],
        heating_below_c: float,
        cooling_above_c: float,
    ) -> None:
        self.trees = trees
        self.zones = zones
        self.heating_below_c = heating_below_c
        self.cooling_above_c = cooling_above_c

    def fit(self, features: pd.DataFrame, target: pd.DataFrame) -> Self:
        """`target` has one column of demand per zone, in the order of `zones`."""
        self.levels_: dict[str, float] = {}
        self.sizes_: dict[str, float] = {}
        self.rules_: dict[str, Ridge] = {}
        used: set[str] = set()
        inputs, rests, weights = [], [], []
        for zone, column in zip(self.zones, target, strict=True):
            demand = target[column].to_numpy()
            table = self._select(features, zone)
            used.update(self._sources(features, zone).values())
            self.levels_[zone] = float(table[USUAL_LEVEL].median())
            self.sizes_[zone] = float(demand.mean())
            linear = self._linear_inputs(table, zone)
            self.rules_[zone] = Ridge(alpha=1.0).fit(linear, demand)
            inputs.append(self._tree_inputs(table, zone))
            # As a share of the zone, so a small zone looks like a large one.
            rests.append((demand - self.rules_[zone].predict(linear)) / self.sizes_[zone])
            # A share of a large zone is more MWh, so it counts more.
            weights.append(np.full(len(table), self.sizes_[zone]))
        weight = np.concatenate(weights)
        self.trees_ = clone(self.trees).fit(
            pd.concat(inputs), np.concatenate(rests), sample_weight=weight / weight.mean()
        )
        self.feature_names_in_ = np.array([n for n in features if n in used], dtype=object)
        return self

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        """Forecast the whole region: the sum of all zones."""
        return self.predict_zones(features).sum(axis="columns").to_numpy()

    def predict_zones(self, features: pd.DataFrame) -> pd.DataFrame:
        """Forecast each zone, one column per zone."""
        forecast = {}
        for zone in self.zones:
            table = self._select(features, zone)
            rule = self.rules_[zone].predict(self._linear_inputs(table, zone))
            rest = self.trees_.predict(self._tree_inputs(table, zone))
            forecast[zone] = rule + rest * self.sizes_[zone]
        return pd.DataFrame(forecast, index=features.index)

    def _sources(self, features: pd.DataFrame, zone: str) -> dict[str, str]:
        """Say which column each input of a zone comes from."""
        # The largest zone has no weather point of its own. It uses the main one.
        own = f"_{zone}" if f"{TEMPERATURE}_{zone}" in features else ""
        demand = {
            name.removesuffix(f"_{zone}"): name
            for name in features
            if name.startswith(PAST_DEMAND) and name.endswith(f"_{zone}")
        }
        shared = {name: name for name in features if SHARED.match(name)}
        return shared | {kind: f"{kind}{own}" for kind in OWN_WEATHER} | demand

    def _select(self, features: pd.DataFrame, zone: str) -> pd.DataFrame:
        """Return the inputs of one zone, with the same names for every zone."""
        sources = self._sources(features, zone)
        return features[list(sources.values())].set_axis(list(sources), axis="columns")

    def _linear_inputs(self, table: pd.DataFrame, zone: str) -> np.ndarray:
        return linear_inputs(table, self.heating_below_c, self.cooling_above_c, self.levels_[zone])

    def _tree_inputs(self, table: pd.DataFrame, zone: str) -> pd.DataFrame:
        demand = [name for name in table if name.startswith(PAST_DEMAND)]
        size = self.sizes_[zone]
        label = np.full(len(table), self.zones.index(zone))
        return table.assign(
            **{name: table[name] / size for name in demand},
            zone=pd.Categorical.from_codes(label, categories=range(len(self.zones))),
        )

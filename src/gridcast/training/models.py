"""The models we compare. All of them are used in the same way: fit, then predict."""

from collections.abc import Mapping

from sklearn.compose import make_column_transformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBRegressor

from gridcast.config import Config
from gridcast.training.backtest import Model
from gridcast.training.baseline import SeasonalNaive
from gridcast.training.two_step import TwoStepModel
from gridcast.training.zones import ZoneModel

Parameters = Mapping[str, float | int | tuple[str, ...]]

# These are labels, not amounts: hour 23 is not "more" than hour 1.
LABELS = ["hour", "day_of_week", "month"]


def make_model(name: str, parameters: Parameters, seed: int) -> Model:
    """Create a new, untrained model."""
    match name:
        case "naive":
            return SeasonalNaive()
        case "ridge":
            return _make_ridge(parameters)
        case "random_forest":
            return RandomForestRegressor(**parameters, random_state=seed, n_jobs=-1)
        case "xgboost":
            return XGBRegressor(**parameters, random_state=seed)
        case "two_step" | "zones":
            trees = dict(parameters)
            own = {key: trees.pop(key) for key in ("heating_below_c", "cooling_above_c")}
            if name == "two_step":
                return TwoStepModel(XGBRegressor(**trees, random_state=seed), **own)
            zones = trees.pop("zones")
            label = {"enable_categorical": True}  # the zone is a name, not an amount
            return ZoneModel(XGBRegressor(**trees, **label, random_state=seed), zones, **own)
        case _:
            raise ValueError(f"unknown model: {name}")


def model_from_config(
    config: Config, name: str | None = None, changes: Mapping[str, float | int] | None = None
) -> Model:
    """Create an untrained model with the settings of a region. By default, the chosen model.

    `changes` replaces some of the settings, to try something new.
    """
    name = name or config.models.final
    parameters = {**config.models.parameters[name], **(changes or {})}
    if name in ("two_step", "zones"):
        # The same limits as for the features, so they are written down only once.
        parameters["heating_below_c"] = config.features.heating_below_c
        parameters["cooling_above_c"] = config.features.cooling_above_c
    if name == "zones":
        parameters["zones"] = tuple(config.demand.zones)
    return make_model(name, parameters, config.models.seed)


def _make_ridge(parameters: Parameters) -> Pipeline:
    """A linear model needs numbers on the same scale and no missing values.

    The pipeline learns the medians and scales from the training data only.
    """
    amounts = make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler())
    prepare = make_column_transformer(
        (OneHotEncoder(handle_unknown="ignore"), LABELS), remainder=amounts
    )
    return make_pipeline(prepare, Ridge(**parameters))

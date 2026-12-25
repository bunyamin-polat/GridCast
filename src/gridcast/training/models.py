"""The models we compare. All of them are used in the same way: fit, then predict."""

from collections.abc import Mapping

from sklearn.compose import make_column_transformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBRegressor

from gridcast.training.backtest import Model
from gridcast.training.baseline import SeasonalNaive

Parameters = Mapping[str, float | int]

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
        case _:
            raise ValueError(f"unknown model: {name}")


def _make_ridge(parameters: Parameters) -> Pipeline:
    """A linear model needs numbers on the same scale and no missing values.

    The pipeline learns the medians and scales from the training data only.
    """
    amounts = make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler())
    prepare = make_column_transformer(
        (OneHotEncoder(handle_unknown="ignore"), LABELS), remainder=amounts
    )
    return make_pipeline(prepare, Ridge(**parameters))

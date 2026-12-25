"""Records training runs and stores models in MLflow."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import BaseModel, ConfigDict
from xgboost import XGBModel

os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

import mlflow
import mlflow.sklearn
import mlflow.xgboost
from mlflow.exceptions import MlflowException
from mlflow.models import get_model_info, infer_signature

CHALLENGER = "challenger"  # passed the quality gate and waits for a decision
CHAMPION = "champion"  # the model in use
PREVIOUS = "previous"  # the champion before this one, to go back to


class RegistrySettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tracking_uri: str
    experiment: str
    model_name: str


@dataclass(frozen=True)
class RegisteredModel:
    version: str
    tags: dict[str, str]
    model: Any


class Registry:
    def __init__(self, settings: RegistrySettings) -> None:
        self._name = settings.model_name
        self._experiment = settings.experiment
        mlflow.set_tracking_uri(settings.tracking_uri)
        self._client = mlflow.MlflowClient(settings.tracking_uri)

    def record(
        self,
        parameters: Mapping[str, Any],
        metrics: Mapping[str, float],
        tags: Mapping[str, str],
        files: list[Path],
        model: Any | None,  # noqa: ANN401
        example: pd.DataFrame,
    ) -> str | None:
        """Save one training run. With a model, also register it as the new challenger.

        Returns the version of the registered model.
        """
        mlflow.set_experiment(self._experiment)
        with mlflow.start_run(tags=dict(tags)):
            mlflow.log_params(dict(parameters))
            mlflow.log_metrics(dict(metrics))
            for file in files:
                mlflow.log_artifact(str(file))
            if model is None:
                return None
            options = {
                "name": "model",
                "signature": infer_signature(example, model.predict(example)),
                "registered_model_name": self._name,
            }
            if isinstance(model, XGBModel):
                info = mlflow.xgboost.log_model(model, **options)
            else:
                # MLflow only loads types that we name here, so a changed file cannot run code.
                info = mlflow.sklearn.log_model(
                    model, skops_trusted_types=["numpy.dtype"], **options
                )
        version = str(info.registered_model_version)
        for key, value in tags.items():
            self._client.set_model_version_tag(self._name, version, key, value)
        self._client.set_registered_model_alias(self._name, CHALLENGER, version)
        return version

    def find(self, alias: str) -> str | None:
        """Return the version with this alias, or None."""
        try:
            return str(self._client.get_model_version_by_alias(self._name, alias).version)
        except MlflowException as error:
            if error.error_code in ("RESOURCE_DOES_NOT_EXIST", "INVALID_PARAMETER_VALUE"):
                return None
            raise

    def load(self, alias: str) -> RegisteredModel:
        """Download the model with this alias."""
        found = self._client.get_model_version_by_alias(self._name, alias)
        uri = f"models:/{self._name}/{found.version}"
        flavor = mlflow.xgboost if "xgboost" in get_model_info(uri).flavors else mlflow.sklearn
        return RegisteredModel(str(found.version), dict(found.tags), flavor.load_model(uri))

    def promote(self) -> tuple[str, str | None]:
        """Make the challenger the champion. Returns the new and the previous version."""
        new, old = self.find(CHALLENGER), self.find(CHAMPION)
        if new is None:
            raise LookupError("there is no challenger to promote")
        if old is not None and old != new:
            self._client.set_registered_model_alias(self._name, PREVIOUS, old)
        self._client.set_registered_model_alias(self._name, CHAMPION, new)
        self._client.delete_registered_model_alias(self._name, CHALLENGER)
        return new, old

    def roll_back(self) -> tuple[str, str]:
        """Make the previous champion the champion again. Returns the new and the old version."""
        previous, current = self.find(PREVIOUS), self.find(CHAMPION)
        if previous is None or current is None:
            raise LookupError("there is no previous model to go back to")
        self._client.set_registered_model_alias(self._name, CHAMPION, previous)
        self._client.set_registered_model_alias(self._name, PREVIOUS, current)
        return previous, current

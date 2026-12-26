"""Records training runs and stores models in MLflow."""

import datetime as dt
import json
import logging
import os
import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import BaseModel, ConfigDict
from xgboost import XGBModel, XGBRegressor

os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")
# Give up quickly when the server is down. The default waits for several minutes.
os.environ.setdefault("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "2")
os.environ.setdefault("MLFLOW_HTTP_REQUEST_TIMEOUT", "15")

import mlflow
import mlflow.sklearn
import mlflow.xgboost
from mlflow.entities.model_registry import ModelVersion
from mlflow.exceptions import MlflowException
from mlflow.models import Model, infer_signature

logger = logging.getLogger(__name__)

# Which weather forecasts a model was trained with.
WEATHER_TAG = "weather"

CHALLENGER = "challenger"  # passed the quality gate and waits for a decision
CHAMPION = "champion"  # the model in use
PREVIOUS = "previous"  # the champion before this one, to go back to
RANGE_FILE = "error_range.json"  # stored next to each model: how far off its forecasts usually are
SHADOW = "shadow"  # forecasts in the background, and nobody sees the result

# MLflow only loads types that we name here, so a changed file cannot run code.
TRUSTED = [
    "numpy.dtype",
    "gridcast.training.two_step.TwoStepModel",
    "gridcast.training.zones.ZoneModel",
    "xgboost.core.Booster",
    "xgboost.sklearn.XGBRegressor",
]


class RegistrySettings(BaseModel):
    """Where MLflow runs, and the names used in it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tracking_uri: str
    experiment: str
    model_name: str


@dataclass(frozen=True)
class RegisteredModel:
    """A model with its version and tags."""

    version: str
    tags: dict[str, str]
    model: Any
    # Unknown for a saved copy from before this was stored with it.
    trained_at: dt.datetime | None = None


class Registry:
    """Talks to MLflow about the models of one region."""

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
        example: pd.DataFrame | None,
        alias: str = CHALLENGER,
    ) -> str | None:
        """Save one training run. With a model, also register it, normally as the new challenger.

        `example` shows the inputs of the model. Returns the version of the registered model.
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
                info = mlflow.sklearn.log_model(model, skops_trusted_types=TRUSTED, **options)
        version = str(info.registered_model_version)
        for key, value in tags.items():
            self._client.set_model_version_tag(self._name, version, key, value)
        self._client.set_registered_model_alias(self._name, alias, version)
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
        model = _load_files(f"models:/{self._name}/{found.version}")
        return RegisteredModel(str(found.version), dict(found.tags), model, _trained_at(found))

    def load_champion(self, folder: Path) -> RegisteredModel:
        """Load the model in use. When MLflow is down, use the copy from the last time."""
        note = folder / "champion.json"
        try:
            found = self._client.get_model_version_by_alias(self._name, CHAMPION)
            version, tags, trained_at = str(found.version), dict(found.tags), _trained_at(found)
            copy = folder / version
            if not copy.exists():
                partial = folder / f"{version}.partial"
                shutil.rmtree(partial, ignore_errors=True)
                mlflow.artifacts.download_artifacts(
                    f"models:/{self._name}/{version}", dst_path=str(partial)
                )
                partial.rename(copy)
            saved = {"version": version, "tags": tags, "trained_at": trained_at.isoformat()}
            note.write_text(json.dumps(saved))
        except MlflowException:
            if not note.exists():
                raise
            saved = json.loads(note.read_text())
            version, tags, time = saved["version"], saved["tags"], saved.get("trained_at")
            trained_at = dt.datetime.fromisoformat(time) if time else None
            logger.warning("MLflow is not available, using the saved copy of version %s", version)
        return RegisteredModel(version, tags, _load_files(str(folder / version)), trained_at)

    def load_range(self, version: str, folder: Path) -> XGBRegressor | None:
        """Load the small model for the range around the forecasts. Older versions have none.

        `folder` is the one of `load_champion`. The file is copied there once.
        """
        copy = folder / version / RANGE_FILE
        if not copy.exists():
            run_id = self._client.get_model_version(self._name, version).run_id
            if RANGE_FILE not in {file.path for file in self._client.list_artifacts(run_id)}:
                return None
            self._client.download_artifacts(run_id, RANGE_FILE, str(copy.parent))
        model = XGBRegressor()
        model.load_model(copy)
        return model

    def metrics(self, version: str) -> dict[str, float]:
        """Return the results that were recorded when this version was trained."""
        run_id = self._client.get_model_version(self._name, version).run_id
        return dict(self._client.get_run(run_id).data.metrics)

    def find_newest_run(self, tags: Mapping[str, str]) -> dict[str, str] | None:
        """Return all tags of the newest run that has the given ones, or None."""
        experiment = self._client.get_experiment_by_name(self._experiment)
        if experiment is None:
            return None
        runs = self._client.search_runs(
            [experiment.experiment_id],
            filter_string=" and ".join(f"tags.{key} = '{value}'" for key, value in tags.items()),
            order_by=["attributes.start_time DESC"],
            max_results=1,
        )
        return dict(runs[0].data.tags) if runs else None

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


def _trained_at(found: ModelVersion) -> dt.datetime:
    """A model is registered as soon as its training ends. MLflow counts in milliseconds."""
    return dt.datetime.fromtimestamp(found.creation_timestamp / 1000, dt.UTC)


def _load_files(uri: str) -> Any:  # noqa: ANN401
    """Load the original model object from a registry address or a local folder."""
    # Model.load only reads the files, so a local copy also works when the server is down.
    flavor = mlflow.xgboost if "xgboost" in Model.load(uri).flavors else mlflow.sklearn
    return flavor.load_model(uri)
